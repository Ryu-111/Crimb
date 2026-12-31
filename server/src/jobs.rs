//! 動画を受け取り、Mac 上の解析コマンドを 1 件ずつ実行するジョブ（`CRIMB_JOBS_DIR` と `CRIMB_JOB_CMD` があるときだけ有効）。
//!
//! - `POST /api/jobs`（本体 = 動画）: `<JOBS_DIR>/<id>/input.<拡張子>` に保存し、`<JOB_CMD> <ジョブのディレクトリ>` を実行する
//! - `GET /api/jobs` / `GET /api/jobs/<id>`: 状態（queued / running / done / failed）、最後の段（ログの `== 段名` 行）、ログの末尾
//! - `POST /api/jobs/<id>/color`（本体 = 色名）: 課題の色の確認。`color.txt` に保存する
//!
//! サーバーは 127.0.0.1 だけで待ち受け、tailnet の中からだけ届く（Tailscale Serve。Funnel は使わない）。
//! 他のサイトからの送信を防ぐため、書き込みには `X-Crimb: 1` ヘッダーを必須にする（付けるとブラウザは事前確認を挟み、このサーバーは許可しない）。

use std::{
    path::{Path, PathBuf},
    process::Stdio,
    sync::Arc,
    time::{SystemTime, UNIX_EPOCH},
};

use axum::{
    Json, Router,
    body::Body,
    extract::{DefaultBodyLimit, Path as UrlPath, State},
    http::{HeaderMap, StatusCode, header},
    routing::{get, post},
};
use futures_util::StreamExt;
use serde_json::{Value, json};
use tokio::{fs, io::AsyncWriteExt, sync::Semaphore};

/// 受け取る動画の上限（4K で数分の動画を想定）
pub const MAX_UPLOAD: u64 = 4 << 30;
/// ログの末尾として返す行数
const TAIL: usize = 12;

#[derive(Clone)]
pub struct Jobs {
    dir: PathBuf,
    cmd: PathBuf,
    // 解析は GPU とメモリを大きく使うので 1 件ずつ
    gate: Arc<Semaphore>,
}

impl Jobs {
    pub fn new(dir: PathBuf, cmd: PathBuf) -> Self {
        Self {
            dir,
            cmd,
            gate: Arc::new(Semaphore::new(1)),
        }
    }

    pub fn dir(&self) -> &Path {
        &self.dir
    }
}

pub fn router(jobs: Jobs) -> Router {
    Router::new()
        .route("/api/jobs", post(create).get(list))
        .route("/api/jobs/{id}", get(status))
        .route("/api/jobs/{id}/result", get(result))
        .route("/api/jobs/{id}/color", post(set_color))
        .layer(DefaultBodyLimit::disable())
        .with_state(jobs)
}

type Res = Result<Json<Value>, (StatusCode, String)>;

fn err(code: StatusCode, msg: &str) -> (StatusCode, String) {
    (code, msg.to_string())
}

fn check_header(h: &HeaderMap) -> Result<(), (StatusCode, String)> {
    if h.get("x-crimb").and_then(|v| v.to_str().ok()) == Some("1") {
        Ok(())
    } else {
        Err(err(StatusCode::FORBIDDEN, "X-Crimb ヘッダーがありません"))
    }
}

/// id は英小文字・数字・`-` だけ（ディレクトリ名に使うので、外から来た値はここで必ず確かめる）
pub fn valid_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 40
        && id
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
}

fn new_id() -> String {
    let t = SystemTime::now().duration_since(UNIX_EPOCH).unwrap();
    format!("{}-{:06x}", t.as_secs(), t.subsec_nanos() & 0xff_ffff)
}

async fn reserve_job_dir(
    root: &Path,
    mut next_id: impl FnMut() -> String,
) -> std::io::Result<(String, PathBuf)> {
    const ATTEMPTS: usize = 16;
    fs::create_dir_all(root).await?;
    let mut last = None;
    for _ in 0..ATTEMPTS {
        let id = next_id();
        let path = root.join(&id);
        match fs::create_dir(&path).await {
            Ok(()) => return Ok((id, path)),
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => last = Some(e),
            Err(e) => return Err(e),
        }
    }
    Err(last.unwrap_or_else(|| {
        std::io::Error::new(
            std::io::ErrorKind::AlreadyExists,
            "could not reserve job directory",
        )
    }))
}

fn extension(h: &HeaderMap) -> Option<&'static str> {
    match h.get(header::CONTENT_TYPE)?.to_str().ok()? {
        "video/mp4" => Some("mp4"),
        "video/quicktime" => Some("mov"),
        "video/webm" => Some("webm"),
        _ => None,
    }
}

async fn create(State(j): State<Jobs>, h: HeaderMap, body: Body) -> Res {
    check_header(&h)?;
    let height = h
        .get("x-crimb-height-cm")
        .map(|value| {
            value
                .to_str()
                .ok()
                .and_then(|text| text.parse::<f64>().ok())
                .filter(|height| (50.0..=250.0).contains(height))
                .ok_or_else(|| {
                    err(
                        StatusCode::BAD_REQUEST,
                        "身長を50〜250 cmで入力してください",
                    )
                })
        })
        .transpose()?;
    let ext = extension(&h).ok_or_else(|| {
        err(
            StatusCode::UNSUPPORTED_MEDIA_TYPE,
            "mp4 / mov / webm の動画を送ってください",
        )
    })?;
    let (id, dir) = reserve_job_dir(&j.dir, new_id)
        .await
        .map_err(|e| err(StatusCode::INTERNAL_SERVER_ERROR, &e.to_string()))?;
    let path = dir.join(format!("input.{ext}"));
    if let Err(e) = save(body, &path).await {
        let _ = fs::remove_dir_all(&dir).await;
        return Err(e);
    }
    if let Some(height) = height
        && let Err(e) = fs::write(dir.join("height-cm.txt"), height.to_string()).await
    {
        let _ = fs::remove_dir_all(&dir).await;
        return Err(err(StatusCode::INTERNAL_SERVER_ERROR, &e.to_string()));
    }
    fs::write(dir.join("state"), "queued").await.ok();
    tokio::spawn(run(j.clone(), dir));
    Ok(Json(json!({ "id": id })))
}

async fn save(body: Body, path: &Path) -> Result<(), (StatusCode, String)> {
    let io = |e: std::io::Error| err(StatusCode::INTERNAL_SERVER_ERROR, &e.to_string());
    let mut file = fs::File::create(path).await.map_err(io)?;
    let mut size = 0u64;
    let mut stream = body.into_data_stream();
    while let Some(chunk) = stream.next().await {
        let chunk = chunk.map_err(|e| err(StatusCode::BAD_REQUEST, &e.to_string()))?;
        size += chunk.len() as u64;
        if size > MAX_UPLOAD {
            return Err(err(StatusCode::PAYLOAD_TOO_LARGE, "動画が大きすぎます"));
        }
        file.write_all(&chunk).await.map_err(io)?;
    }
    if size == 0 {
        return Err(err(StatusCode::BAD_REQUEST, "動画が空です"));
    }
    file.flush().await.map_err(io)
}

async fn run(j: Jobs, dir: PathBuf) {
    let _permit = j.gate.acquire().await;
    fs::write(dir.join("state"), "running").await.ok();
    let ok = async {
        let log = std::fs::File::create(dir.join("log.txt"))?;
        let status = tokio::process::Command::new(&j.cmd)
            .arg(&dir)
            .stdin(Stdio::null())
            .stdout(log.try_clone()?)
            .stderr(log)
            .status()
            .await?;
        Ok::<_, std::io::Error>(status.success())
    }
    .await
    .unwrap_or(false);
    fs::write(dir.join("state"), if ok { "done" } else { "failed" })
        .await
        .ok();
}

async fn read_job(dir: &Path, id: &str) -> Option<Value> {
    let state = fs::read_to_string(dir.join("state")).await.ok()?;
    let log = fs::read_to_string(dir.join("log.txt"))
        .await
        .unwrap_or_default();
    let lines: Vec<&str> = log.lines().collect();
    let stage = lines
        .iter()
        .rev()
        .find_map(|l| l.strip_prefix("== "))
        .unwrap_or("");
    let tail = lines[lines.len().saturating_sub(TAIL)..].join("\n");
    let color = fs::read_to_string(dir.join("color.txt")).await.ok();
    let video_hash = fs::read_to_string(dir.join("video.sha256")).await.ok();
    Some(
        json!({ "id": id, "state": state.trim(), "stage": stage, "tail": tail, "color": color, "videoHash": video_hash }),
    )
}

async fn status(State(j): State<Jobs>, UrlPath(id): UrlPath<String>) -> Res {
    if !valid_id(&id) {
        return Err(err(StatusCode::NOT_FOUND, "ジョブがありません"));
    }
    read_job(&j.dir.join(&id), &id)
        .await
        .map(Json)
        .ok_or_else(|| err(StatusCode::NOT_FOUND, "ジョブがありません"))
}

async fn result(State(j): State<Jobs>, UrlPath(id): UrlPath<String>) -> Res {
    let missing = || err(StatusCode::NOT_FOUND, "解析結果がありません");
    if !valid_id(&id) {
        return Err(missing());
    }
    let dir = j.dir.join(id);
    if fs::read_to_string(dir.join("state")).await.as_deref().ok() != Some("done") {
        return Err(missing());
    }
    let path = dir.join("result.json");
    let size = fs::metadata(&path).await.map_err(|_| missing())?.len();
    if size > 16 * 1024 * 1024 {
        return Err(err(
            StatusCode::INTERNAL_SERVER_ERROR,
            "解析結果が大きすぎます",
        ));
    }
    let bytes = fs::read(path).await.map_err(|_| missing())?;
    serde_json::from_slice(&bytes).map(Json).map_err(|_| {
        err(
            StatusCode::INTERNAL_SERVER_ERROR,
            "解析結果を読み込めません",
        )
    })
}

async fn list(State(j): State<Jobs>) -> Res {
    let mut out = vec![];
    if let Ok(mut rd) = fs::read_dir(&j.dir).await {
        while let Ok(Some(e)) = rd.next_entry().await {
            let id = e.file_name().to_string_lossy().to_string();
            if valid_id(&id)
                && let Some(v) = read_job(&e.path(), &id).await
            {
                out.push(v);
            }
        }
    }
    out.sort_by(|a, b| b["id"].as_str().cmp(&a["id"].as_str()));
    Ok(Json(json!(out)))
}

const COLORS: [&str; 9] = [
    "red", "orange", "yellow", "green", "blue", "purple", "pink", "white", "black",
];

async fn set_color(
    State(j): State<Jobs>,
    UrlPath(id): UrlPath<String>,
    h: HeaderMap,
    body: String,
) -> Res {
    check_header(&h)?;
    let color = body.trim();
    if !valid_id(&id) || !COLORS.contains(&color) {
        return Err(err(StatusCode::BAD_REQUEST, "色かジョブが正しくありません"));
    }
    let dir = j.dir.join(&id);
    if !fs::try_exists(dir.join("state")).await.unwrap_or(false) {
        return Err(err(StatusCode::NOT_FOUND, "ジョブがありません"));
    }
    fs::write(dir.join("color.txt"), color)
        .await
        .map_err(|e| err(StatusCode::INTERNAL_SERVER_ERROR, &e.to_string()))?;
    Ok(Json(json!({ "id": id, "color": color })))
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::http::Request;
    use tower::ServiceExt;

    fn setup(script: &str) -> (Router, PathBuf) {
        static NEXT_FIXTURE: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
        let pid = std::process::id();
        let base = loop {
            let sequence = NEXT_FIXTURE.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
            let base = std::env::temp_dir().join(format!("crimb-jobs-{pid}-{sequence}"));
            match std::fs::create_dir(&base) {
                Ok(()) => break base,
                Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {}
                Err(error) => panic!("failed to create test fixture: {error}"),
            }
        };
        std::fs::create_dir(base.join("jobs")).unwrap();
        let cmd = base.join("cmd.sh");
        std::fs::write(&cmd, format!("#!/bin/sh\n{script}\n")).unwrap();
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            std::fs::set_permissions(&cmd, std::fs::Permissions::from_mode(0o755)).unwrap();
        }
        (router(Jobs::new(base.join("jobs"), cmd)), base.join("jobs"))
    }

    fn upload(ct: &str, header: bool, body: &'static [u8]) -> Request<Body> {
        let mut r = Request::post("/api/jobs").header(header::CONTENT_TYPE, ct);
        if header {
            r = r.header("x-crimb", "1");
        }
        r.body(Body::from(body)).unwrap()
    }

    async fn json_of(res: axum::response::Response) -> Value {
        let b = axum::body::to_bytes(res.into_body(), 1 << 20)
            .await
            .unwrap();
        serde_json::from_slice(&b).unwrap()
    }

    async fn wait_state(app: &Router, id: &str) -> Value {
        for _ in 0..100 {
            let v = json_of(
                app.clone()
                    .oneshot(
                        Request::get(format!("/api/jobs/{id}"))
                            .body(Body::empty())
                            .unwrap(),
                    )
                    .await
                    .unwrap(),
            )
            .await;
            if v["state"] == "done" || v["state"] == "failed" {
                return v;
            }
            tokio::time::sleep(std::time::Duration::from_millis(30)).await;
        }
        panic!("job did not finish");
    }

    #[tokio::test]
    async fn upload_runs_command_and_reports_stage() {
        let (app, dir) = setup(r#"echo "== wall"; test -s "$1/input.mp4" && echo "== done""#);
        let res = app
            .clone()
            .oneshot(upload("video/mp4", true, b"fake"))
            .await
            .unwrap();
        assert_eq!(res.status(), StatusCode::OK);
        let id = json_of(res).await["id"].as_str().unwrap().to_string();
        let v = wait_state(&app, &id).await;
        assert_eq!(v["state"], "done");
        assert_eq!(v["stage"], "done");
        assert_eq!(
            std::fs::read(dir.join(&id).join("input.mp4")).unwrap(),
            b"fake"
        );
        let list = json_of(
            app.oneshot(Request::get("/api/jobs").body(Body::empty()).unwrap())
                .await
                .unwrap(),
        )
        .await;
        assert_eq!(list[0]["id"], id.as_str());
    }

    #[tokio::test]
    async fn failing_command_is_failed() {
        let (app, _) = setup("exit 3");
        let id = json_of(
            app.clone()
                .oneshot(upload("video/webm", true, b"x"))
                .await
                .unwrap(),
        )
        .await["id"]
            .as_str()
            .unwrap()
            .to_string();
        assert_eq!(wait_state(&app, &id).await["state"], "failed");
    }

    #[tokio::test]
    async fn passes_height_and_returns_completed_result() {
        let (app, _) = setup(
            r#"test "$(cat "$1/height-cm.txt")" = 172.5 &&
            printf '{"wall":{"vertices":[],"triangles":[]},"advice":[]}' > "$1/result.json""#,
        );
        let request = |height: &'static str| {
            Request::post("/api/jobs")
                .header("content-type", "video/webm")
                .header("x-crimb", "1")
                .header("x-crimb-height-cm", height)
                .body(Body::from("video"))
                .unwrap()
        };
        let bad = app.clone().oneshot(request("NaN")).await.unwrap();
        assert_eq!(bad.status(), StatusCode::BAD_REQUEST);
        let accepted = json_of(app.clone().oneshot(request("172.5")).await.unwrap()).await;
        let id = accepted["id"].as_str().unwrap();
        assert_eq!(wait_state(&app, id).await["state"], "done");
        let result = app
            .oneshot(
                Request::get(format!("/api/jobs/{id}/result"))
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        assert_eq!(result.status(), StatusCode::OK);
        assert_eq!(json_of(result).await["advice"], json!([]));
    }

    #[tokio::test]
    async fn rejects_missing_header_bad_type_and_empty() {
        let (app, dir) = setup("true");
        assert_eq!(
            app.clone()
                .oneshot(upload("video/mp4", false, b"x"))
                .await
                .unwrap()
                .status(),
            StatusCode::FORBIDDEN
        );
        assert_eq!(
            app.clone()
                .oneshot(upload("text/html", true, b"x"))
                .await
                .unwrap()
                .status(),
            StatusCode::UNSUPPORTED_MEDIA_TYPE
        );
        assert_eq!(
            app.oneshot(upload("video/mp4", true, b""))
                .await
                .unwrap()
                .status(),
            StatusCode::BAD_REQUEST
        );
        assert_eq!(
            std::fs::read_dir(dir).unwrap().count(),
            0,
            "失敗した送信はディレクトリを残さない"
        );
    }

    #[tokio::test]
    async fn reserve_job_dir_skips_existing_id_and_keeps_bytes() {
        let (_, dir) = setup("true");
        std::fs::create_dir_all(dir.join("job-a")).unwrap();
        std::fs::write(dir.join("job-a").join("input.mp4"), b"synthetic").unwrap();
        let mut ids = ["job-a", "job-b"].into_iter();
        let (id, path) = reserve_job_dir(&dir, || ids.next().unwrap().to_string())
            .await
            .unwrap();
        assert_eq!(id, "job-b");
        assert_eq!(path, dir.join("job-b"));
        assert_eq!(
            std::fs::read(dir.join("job-a").join("input.mp4")).unwrap(),
            b"synthetic"
        );
    }

    #[tokio::test]
    async fn color_is_validated() {
        let (app, _) = setup("true");
        let id = json_of(
            app.clone()
                .oneshot(upload("video/mp4", true, b"x"))
                .await
                .unwrap(),
        )
        .await["id"]
            .as_str()
            .unwrap()
            .to_string();
        let post = |uri: String, body: &'static str| {
            Request::post(uri)
                .header("x-crimb", "1")
                .body(Body::from(body))
                .unwrap()
        };
        assert_eq!(
            app.clone()
                .oneshot(post(format!("/api/jobs/{id}/color"), "green"))
                .await
                .unwrap()
                .status(),
            StatusCode::OK
        );
        assert_eq!(
            app.clone()
                .oneshot(post(format!("/api/jobs/{id}/color"), "rm -rf"))
                .await
                .unwrap()
                .status(),
            StatusCode::BAD_REQUEST
        );
        assert_eq!(
            app.clone()
                .oneshot(post("/api/jobs/..%2Fx/color".into(), "green"))
                .await
                .unwrap()
                .status(),
            StatusCode::BAD_REQUEST
        );
        assert_eq!(wait_state(&app, &id).await["color"], "green");
    }

    #[test]
    fn ids() {
        assert!(valid_id("1797-00ab12"));
        for bad in ["", "../x", "a/b", "A", "x".repeat(41).as_str()] {
            assert!(!valid_id(bad), "{bad}");
        }
    }
}
