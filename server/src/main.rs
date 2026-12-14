//! crimb-serve: Crimb を 127.0.0.1 だけで配信する静的サーバー（Tailscale Serve などの裏に置く）。
//!
//! - `crimb-serve [ROOT]`: ROOT（既定 `dist`）のファイルを配信する
//! - `CRIMB_ROUTES=routes.json`: `{"/URL": "ファイル"}` に載ったものだけを配信する（パスは JSON からの相対）
//! - `CRIMB_PORT`: 待ち受けポート（既定 18783）
//! - `CRIMB_JOBS_DIR` と `CRIMB_JOB_CMD`: 動画を受け取って Mac で解析するジョブを有効にする（jobs.rs）。結果は `/jobs/<id>/` で見られる

mod jobs;

use std::{collections::HashMap, env, path::Path};

use axum::{
    Router,
    extract::Request,
    http::{HeaderValue, header},
    middleware::{self, Next},
    response::Response,
};
use tower_http::{
    compression::{
        CompressionLayer, CompressionLevel, DefaultPredicate, Predicate,
        predicate::NotForContentType,
    },
    services::{ServeDir, ServeFile},
};

// 外部への通信を許さない（動画やユーザーデータを外に出さない）。wasm と Worker のために eval と blob: は許す。
const CSP: &str = "default-src 'self' data: blob:; connect-src 'self' blob: data:; \
script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'";

async fn security_headers(req: Request, next: Next) -> Response {
    let long_cache = [".wasm", ".task", ".onnx"]
        .iter()
        .any(|ext| req.uri().path().ends_with(ext));
    let mut res = next.run(req).await;
    let h = res.headers_mut();
    let cache = if long_cache {
        "private, max-age=86400"
    } else {
        "private, no-store"
    };
    h.insert(header::CACHE_CONTROL, HeaderValue::from_static(cache));
    h.insert(
        header::CONTENT_SECURITY_POLICY,
        HeaderValue::from_static(CSP),
    );
    h.insert(
        header::X_CONTENT_TYPE_OPTIONS,
        HeaderValue::from_static("nosniff"),
    );
    h.insert(
        header::REFERRER_POLICY,
        HeaderValue::from_static("no-referrer"),
    );
    h.insert(
        header::X_FRAME_OPTIONS,
        HeaderValue::from_static("SAMEORIGIN"),
    );
    // cross-origin isolation。SharedArrayBuffer が使え、onnxruntime-web を複数スレッドで動かせる（src/pose/threads.ts）
    h.insert(
        "cross-origin-opener-policy",
        HeaderValue::from_static("same-origin"),
    );
    h.insert(
        "cross-origin-embedder-policy",
        HeaderValue::from_static("require-corp"),
    );
    res
}

fn load_routes(path: &Path) -> Result<HashMap<String, String>, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let routes: HashMap<String, String> =
        serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?;
    if let Some(url) = routes.keys().find(|u| !u.starts_with('/')) {
        return Err(format!("URL は / で始めてください: {url}"));
    }
    Ok(routes)
}

fn app(
    root: &Path,
    routes: Option<(&Path, HashMap<String, String>)>,
    jobs: Option<jobs::Jobs>,
) -> Router {
    let mut router = match routes {
        // 一覧にない URL は 404。ディレクトリを丸ごとは見せない
        Some((base, map)) => map.into_iter().fold(Router::new(), |r, (url, file)| {
            r.route_service(&url, ServeFile::new(base.join(file)))
        }),
        None => Router::new().fallback_service(ServeDir::new(root)),
    };
    if let Some(j) = jobs {
        router = router
            .nest_service("/jobs", ServeDir::new(j.dir()))
            .merge(jobs::router(j));
    }
    // 画像・モデル（octet-stream）は圧縮しても縮まないので素通し
    let compress =
        DefaultPredicate::new().and(NotForContentType::const_new("application/octet-stream"));
    router
        .layer(
            CompressionLayer::new()
                .quality(CompressionLevel::Fastest)
                .compress_when(compress),
        )
        .layer(middleware::from_fn(security_headers))
}

#[tokio::main]
async fn main() -> Result<(), String> {
    let root = env::args().nth(1).unwrap_or_else(|| "dist".into());
    let routes_path = env::var("CRIMB_ROUTES").ok();
    let routes = match &routes_path {
        Some(p) => {
            let p = Path::new(p);
            Some((p.parent().unwrap_or(Path::new(".")), load_routes(p)?))
        }
        None => None,
    };
    let port: u16 = match env::var("CRIMB_PORT") {
        Ok(p) => p
            .parse()
            .map_err(|_| format!("CRIMB_PORT が不正です: {p}"))?,
        Err(_) => 18783,
    };
    let jobs = match (env::var("CRIMB_JOBS_DIR"), env::var("CRIMB_JOB_CMD")) {
        (Ok(dir), Ok(cmd)) => Some(jobs::Jobs::new(dir.into(), cmd.into())),
        _ => None,
    };
    let listener = tokio::net::TcpListener::bind(("127.0.0.1", port))
        .await
        .map_err(|e| e.to_string())?;
    eprintln!("crimb-serve: http://127.0.0.1:{port}/");
    axum::serve(listener, app(Path::new(&root), routes, jobs))
        .await
        .map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::{body::Body, http::StatusCode};
    use tower::ServiceExt;

    fn fixture() -> std::path::PathBuf {
        let dir = env::temp_dir().join(format!("crimb-serve-{}", std::process::id()));
        std::fs::create_dir_all(dir.join("www")).unwrap();
        std::fs::write(dir.join("www/index.html"), "<!doctype html>".repeat(10)).unwrap();
        std::fs::write(dir.join("www/m.task"), [0u8; 64]).unwrap();
        std::fs::write(dir.join("secret.txt"), "x").unwrap();
        dir
    }

    async fn get(app: Router, method: &str, uri: &str, gzip: bool) -> Response {
        let mut req = Request::builder().method(method).uri(uri);
        if gzip {
            req = req.header(header::ACCEPT_ENCODING, "gzip");
        }
        app.oneshot(req.body(Body::empty()).unwrap()).await.unwrap()
    }

    #[tokio::test]
    async fn serves_dir_with_headers_and_gzip() {
        let dir = fixture();
        let res = get(app(&dir.join("www"), None, None), "GET", "/", true).await;
        assert_eq!(res.status(), StatusCode::OK);
        assert_eq!(res.headers()[header::CONTENT_ENCODING], "gzip");
        assert_eq!(res.headers()[header::CACHE_CONTROL], "private, no-store");
        assert_eq!(res.headers()["cross-origin-opener-policy"], "same-origin");
        assert_eq!(
            res.headers()["cross-origin-embedder-policy"],
            "require-corp"
        );
        assert!(
            res.headers()[header::CONTENT_SECURITY_POLICY]
                .to_str()
                .unwrap()
                .contains("connect-src 'self'")
        );

        let res = get(app(&dir.join("www"), None, None), "GET", "/m.task", true).await;
        assert_eq!(
            res.headers()[header::CACHE_CONTROL],
            "private, max-age=86400"
        );
        assert!(res.headers().get(header::CONTENT_ENCODING).is_none());
    }

    #[tokio::test]
    async fn rejects_traversal_and_writes() {
        let dir = fixture();
        let www = dir.join("www");
        assert_eq!(
            get(app(&www, None, None), "GET", "/../secret.txt", false)
                .await
                .status(),
            StatusCode::NOT_FOUND
        );
        assert_eq!(
            get(app(&www, None, None), "GET", "/%2e%2e/secret.txt", false)
                .await
                .status(),
            StatusCode::NOT_FOUND
        );
        assert_eq!(
            get(app(&www, None, None), "POST", "/", false)
                .await
                .status(),
            StatusCode::METHOD_NOT_ALLOWED
        );
    }

    #[tokio::test]
    async fn routes_map_only_serves_listed() {
        let dir = fixture();
        let json = dir.join("routes.json");
        std::fs::write(
            &json,
            r#"{"/": "www/index.html", "/model.task": "www/m.task"}"#,
        )
        .unwrap();
        let map = load_routes(&json).unwrap();
        let app = app(&dir, Some((&dir, map)), None);
        assert_eq!(
            get(app.clone(), "GET", "/", false).await.status(),
            StatusCode::OK
        );
        assert_eq!(
            get(app.clone(), "HEAD", "/model.task", false)
                .await
                .status(),
            StatusCode::OK
        );
        assert_eq!(
            get(app.clone(), "GET", "/secret.txt", false).await.status(),
            StatusCode::NOT_FOUND
        );
        assert_eq!(
            get(app, "GET", "/www/index.html", false).await.status(),
            StatusCode::NOT_FOUND
        );
    }

    #[test]
    fn routes_must_be_absolute() {
        let dir = fixture();
        let json = dir.join("bad.json");
        std::fs::write(&json, r#"{"x": "www/index.html"}"#).unwrap();
        assert!(load_routes(&json).is_err());
    }
}
