# 引き継ぎメモ（Claude Code / Codex 共通）

作業を始める前にこのファイルを読み、終える前に更新する。書くのは「次の人が 5 分で続きに入れる」ための事実だけにする。
完了したタスクの一覧は [TASKS.md](TASKS.md) が持つので、ここには書かない（進行中・判断待ち・次の一手だけ）。

## 書き方

- 先頭の「現在」を上書きする。古い内容は消してよい（履歴は git log と PR にある）
- ブランチ・PR 番号・最後に通したチェック（lint / typecheck / test / build / e2e）を必ず書く
- 判断が必要なこと（ユーザー確認待ちなど）は「判断待ち」に分けて書く
- 数値（精度など）は、測った方法と一緒に書く。測っていない数値は書かない
- ユーザーの動画や個人データの中身はここに書かない（置き場所だけ書く）

## 現在（2026-12-15 更新: Mac で動画を受けて解析するジョブ）

ブランチ `claude/serve-jobs`。crimb-serve に `CRIMB_JOBS_DIR` / `CRIMB_JOB_CMD` を付けると、`POST /api/jobs`（本体 = 動画、`X-Crimb: 1` 必須）で受け取り、`<CMD> <ジョブのディレクトリ>` を 1 件ずつ実行する（server/src/jobs.rs）。進み具合はログの `== 段名` 行。結果は `/jobs/<id>/`。課題の色は `POST /api/jobs/<id>/color`。

- 判断済み（2026-12-15 ユーザー）: 動画は **自分の Tailscale tailnet 内の Mac にだけ** 送ってよい。サーバーは 127.0.0.1 待ち受け + `tailscale serve`（Funnel は使わない）
- Mac 側（Git 管理外、`test-fixtures/private/exp/3d/`）: `job.sh` → `wall_build.py`（60 コマから人を YOLO で隠し SIFT で重ねた壁、DA3METRIC-LARGE の奥行き、法線のまとまりで面、ホールド候補）→ `wall_view.py`（view.html）。ポータル（8785）に「動画を Mac に送って解析」と進み具合・色の確認を追加（portal/jobs.js）
- 測った値: 165310（別の壁、117MB）を Tailscale 経由のブラウザ（Playwright、390px）から送信し、完了まで 109 秒、外部リクエスト 0 件、色の保存まで確認（2026-12-15 00:55 JST）。165537 / 165310 とも 60/60 コマを位置合わせ
- **未解決**: 面の傾斜は実測と合わない。165537 は手作業の geometry.json（7〜21° 前傾）に対し自動は −9〜+6°、165310 は見た目で明らかに前傾なのに ±5°。単眼の奥行きを広いパノラマにかけているのが原因の見込み。次は DA3 の多視点（人を隠した複数コマ）で形を出す。正解として壁 1 つの傾斜の実測をユーザーに依頼中
- 未対応: 新しい壁での骨格・接触・荷重（runs/stage*.sh は pano 幅 1878 など今の壁の定数に依存）
- チェック: cargo fmt / clippy / test 9 件、lint / typecheck / test / build

## 前回（2026-12-15: 推定の複数スレッド化）

ブランチ `claude/wasm-threads`。crimb-serve（server/）に COOP/COEP を付け、cross-origin isolation のときだけ onnxruntime-web（YOLO・深度）を CPU の数（上限 4）のスレッドで動かす（`src/pose/threads.ts`）。GitHub Pages は従来どおり 1 スレッド。ort の wasm と Worker 用 .mjs は `public/ort/`（fetch-models が置く）から読む。バンドル内の wasm を使うと Worker が `document is not defined` で落ちたため。

- 測り方: `test-fixtures/private/new/pw-threads.config.ts`（Git 管理外）で e2e/pose-regression.spec.ts を実行。1 スレッド = vite preview、複数 = crimb-serve 18784。M1、2026-12-15
- 結果: eric 2.4 → 1.9 分、garrett 1.2 → 1.1 分。検出率・手・足は完全一致（eric 0.935・10/11、garrett 0.983・6/10）。MediaPipe 側は変わらないので短縮は YOLO 分だけ
- YOLO26n / YOLO26s / RTMO-s の比較（`scripts/compare-pose-models.py`、ブランチ `claude/pose-model-compare` に WIP）: RTMO-s は 1 回 310〜370ms（YOLO11n の約 10 倍）で不採用。YOLO26n は速さ同じ・動画で増減あり。アプリ上の比較が次
- 判断済み（2026-12-15 ユーザー）: 動画・解析データを **自分の Tailscale tailnet 内の Mac にだけ** 送ってよい。tailnet の外（Funnel・クラウド）は不可
- 次の一手: Mac 側の Rust 推論サーバー（動画を受けて Core ML で解析し、3D ビューアの一覧に登録）
- チェック: lint / typecheck / test 111 件 / build / e2e --grep-invert @pose 8 件 / cargo fmt・clippy・test

## 前回（2026-12-14: Mac での深度推定実験）

ブランチ `claude/arch-3d-handoff`（PR なし）。noddy の `test-fixtures/private/exp/3d/` に実験環境と README（Git 管理外）。MediaPipe 1.2.3 のログ送信クラスを除去し、実行時の姿勢推定CDNフォールバックを廃止。scripts/vision-local.mjs は未確認の版でビルドを止める。lint、typecheck、test 108件、build、e2e --grep-invert @pose 8件通過。

最新は PORTAL.md。Tailscale 8783 の一覧から解析済み3本と端末内の新規解析を選択。詳細版は portal/detail.html。portal/test.cjs で新規2秒10コマ・既存3本の閲覧・指荷重と腱張力の切替を確認。修正後の試験で外部リクエストとPOSTは0件。次は未登録の壁・動画での荷重解析への接続。新規は骨格・手指のみ。

前版は hands/joint/view.html（JOINT.md、Git管理外）。配信用 tension.html に反映。6ホールド575手コマで同時最適化。固定対応1966点の指腹目標との距離中央値14.34→9.89mm。共通1535手コマの保留753→742。test_joint.py、Chrome 390/1440px verify_joint.cjs と Tailscale経由 verify_joint_remote.cjs 通過。次は個別指の正解ラベルと別視点で検証。

前版は hands/v2/view.html（RIGHT.md、Git管理外）。配信用 tension.html に反映。右手の反転・指先軸推定、指別時系列判定、遮蔽時の指腹中心を追加。共通1530手コマで保留880→752、右手追加15点の目視位置との平均距離4.94→4.77px（原寸）。test_right.py、Chrome 390/1440px verify_right.cjs と Tailscale経由 verify_right_remote.cjs 通過。次は握り方の正解ラベルと別視点による奥行き検証。

前版は hands/view.html（HANDS.md、Git管理外）。配信用 tension.html に反映。手専用モデル＋3D IK採用307手コマ。条件固定後の追加目視14点で指先代表位置の平均誤差3.84→3.10px（原寸）、共通1528手コマで保留921→883。test_hand.py、Chrome 390/1440px verify_hand.cjs と Tailscale経由 verify_hand_remote.cjs 通過。次は右手と奥行きの独立評価。

前版は hands/previous.html（TENSION.md、Git管理外）。同一保持内で補助指と前後の角度を集計し保留994→921/1528手コマ。深指屈筋腱の投影等価張力は摩擦0.8で147手コマ。test_tension.py、Tailscale Serve 8783経由のChrome 390/1440px verify_tension.cjs通過（同じMac）。次は別端末と独立正解で検証。停止手順はTENSION.md。

前版は tendon.html（TENDON.md、Git管理外）。投影角・指別の曲げ連動を接触候補に反映。前後7コマ中4以上一致で接触候補1528手コマ中オープン377、ハーフカチ157、保留994。test_finger.py、test_tendon.py、Chrome 390/1440px verify_tendon.cjs 通過。次は近接映像との照合。腱張力と分類精度は未検証。

前版は grip.html（GRIP.md、Git管理外）。DA3METRIC-LARGE固定で正面と仮定側面を使用。低信頼指先77点を24手コマで推定。荷重入力あり1312手コマで摩擦係数0.5/0.8/1.1別の配分採択176/451/562（摩擦円錐・合力・モーメント残差等で選別、精度ではない）。test_grip.py、Chrome 390/1440px verify_grip.cjs 通過。次は実形状・指別荷重の検証。左右同時解ではない。

前版は distal.html（DISTAL.md、Git管理外）。test_distal.py、Chrome 390/1440px verify_distal.cjs 通過。同一動画12コマの目視ラベルに対する元画像距離中央値はMediaPipe比で指先17点13.04→4.67px、靴先21点16.09→6.92px。既存79関節は人物枠216px換算で前版2.04→2.09px。人工欠損5コマ4695点の既存推定への誤差中央値は壁座標で直線補間0.832→0.647px。次は別区間での目視評価。実遮蔽中の位置・指の奥行きは未検証。

前版は bones.html（BONES.md、Git管理外）。RTMPose-M反転推定を含む融合で再構築。人物枠長辺216pxに正規化した別8コマ56点の目視位置との距離中央値3.40→2.66px。合成3Dの四肢8本の骨長標準偏差平均2.09→1.61cm（1347コマ、奥行きの真値は不明）。test_bones.py、Chrome 390/1440px verify_bones.cjs 通過。

旧版は atlas.html（ATLAS.md、Git管理外）。17ブランド4707輪郭。各社12枚を加工した登録写真の再検索でメーカー1位146/204→168/204。全17社各30件・上位8件・100回でAgripp首位94回。実物の正解未確認。atlas_validate.py、atlas_compare.py、Chrome 390px verify_atlas.cjs の18条件を確認。

旧5社版は market.html（MARKET.md、Git管理外）。5社3294輪郭、各社336件を100回抽出。上位8件でArtLine 23.0、Flathold 22.8、XCult 21.7。上位4件でXCult首位。実メーカー未確定。test_market.py と Chrome 390px verify_market.cjs 通過。

旧2社版は series.html（SERIES.md、Git管理外）。2社2044輪郭、各ホールド4枚の上位45件でシリーズ共通性を加味。首位の相対スコアは単体集計63.1→63.4、1個ずつ除外して14/14で首位維持。正解率は未評価。test_series.py と Chrome 390px verify_series.cjs 通過。

前段の実験は visual.html（VISUAL.md、Git管理外）。Flathold・Cheeta写真2044輪郭、回転縮小ぼかしの単画像120件（20〜55px）で同一切り出し1位104→108、メーカー116→116。実物の正解は未確認。test_visual.py / visual_eval.py / visual_low.py / Chrome 390px verify_visual.cjs 確認。

メーカー照合版は brands.html（Git 管理外、BRANDS.md）。3D 30点にFlathold・Cheeta公式写真の色領域から抽出した輪郭1309件を追加。元動画の14個×4コマでOCRの複数コマ一致0件。test_brand.py、Chrome 390px verify_brand.cjs 通過。

別ビューア mount.html（Git 管理外、MOUNT.md 参照）。fit_mount.py で右手系に補正して30点を10°刻みで再照合。輪郭・相関・ドーム比較の全条件通過0/14。裏面は仮説比較のみ。test_rear.py と Chrome verify_rear.cjs / verify_rear_phone.cjs 通過。元の course.html は変更なし。

ローカル実験は surfaces.py → surface_view.py で再生成。4推定の接触法線は半径5/9pxの平面差20°以内、足先回転は15fpsの7コマ。Chrome 390pxで verify_surface / verify_transfer / verify_yellow / test_rig (.cjs) 通過。実ホールドと公開見本の対応・力の実測検証は未実施。
Mac で元の作業ツリーの `test-fixtures/private/` の動画1本から等間隔に20コマを抽出。compare.py で DA3-SMALL（20視点一括）と DA3METRIC-LARGE（単画像）は MPS・CPU フォールバック許可で各20枚（幅154×高さ280）、Depth Pro 2 S w4 は Core ML で20枚（854×480、中央切り出し）の有限かつ各画像内で値の変化がある出力を確認。画角・単位が異なり、精度は未評価。

ローカルの height/compare.html に単一視点の点群比較を保存。頭頂と足底の画像座標と頭・足首付近の深度からカメラ縦軸への投影長を4コマで試算。実身長との照合待ち。
ローカル実験の course.html は count.py / ensemble.py で上端の線分を分割し、標本間隔4種×追加面のペナルティ3種で12通りとも4面。上端が見えることを前提に外縁は手動近似。画像と3モデルの深度から共通の直線境界を選び、各モデルの連続平面と係数平均の合成を表示。実測精度は未検証。人体は track.py → extract_body.py / crop_pose.py → fuse.py → footage.py → contacts.py → contact_view.py。旧版は baseline-body.json に保存。静止した指先・つま先と壁の色・凹凸から接触候補を取り、身長から近似した骨長と時間連続性で奥行きを最適化。候補2点未満と離壁後は距離非表示。合成モデルで1肢ずつ全編の接触制約を除外し、残り2点以上のとき除外肢の推定接触点までの長さと仮定した手足の長さの絶対差を平均。旧18.8cm→新10.2cm（同じ換算尺度）。実測精度は不明。Chrome test_rig.cjs で再生・41秒シーク・4表示・側面・壁のみ確認。最終生成は solver.py（balance.py）→ balanced_view.py。旧 contacts.py / chain_view.py の結果と区別する。固定接触候補での手足の移動を抑え、9コマ連続で2点以上の区間で重心加速度と支持力・重力、準静的な重心回りモーメントの残差を最小化。合成で1肢ずつ除外した同一2876件の平均絶対差は10.21→9.02cm、左足は8.92→9.06cm。実荷重・実寸の検証ではない。test_balance.py と test_rig.cjs 通過。14体節の質量加重平均で重心を推定。腰と体幹を半径10cm・11cmのカプセルで近似し各軸21点で最短距離を評価。壁との重なりは干渉と表示。重心の平行移動と股関節中点の壁面距離の回帰、Chrome test_rig.cjs を確認。体厚・体節配分と距離は実測未確認。
最新のローカル再生成は detail_solver.py → loads.py → load_view.py（旧ビューア生成は不要）。手の指・かかと・つま先の方向と骨長の時間変動を制約。合成で1肢ずつ除外した2876件の平均絶対差9.02→8.98cm、右手・右足は微悪化。荷重は接触位置を集約し同じ候補への力をベクトル加算。手首・足首の外力モーメントは接触反力との外積。実測値ではない。Chrome test_rig.cjs / verify_load.cjs で動画同期・4表示・側面・荷重一覧・ピーク移動・離壁後の非表示を確認。体重や動画由来データは Git 管理外。
課題は同じテープまたは同色ホールドで指定される。今回は手足とも黄色。最終生成は yellow_solver.py → route_view.py。route_mask.py は色領域を抽出し、隣接する2個だけ画像上で手動分割。接触候補14個中13個で合成モデルの荷重を表示。番号は初回接触推定順。verify_yellow.cjs と test_rig.cjs を確認。現在は下記の表示を使用。
最新の実験は tape.py（strips.py）と heavy.py → fine.py → transfer.py → assemble.py で course.html を生成。英字は同じ壁から採った見本と照合し、色テープは平行な縁を持つ近接短冊を検出。候補の表示のみで課題指定は黄色のまま。姿勢2モデルの末端方向を統合し、方向差45度以上または低信頼ならモーメント等を保留。左右の鉛直支持力・反力の作用線と関節中心との距離・前腕とすねの軸角を確認可能。足底圧と実荷重は未検証。Chrome verify_transfer.cjs / verify_yellow.cjs / test_rig.cjs 通過。
カタログ置換と足元からの連鎖: catalog/ に公開スキャン30点。match.py → baseline_dome.py → catalog_gate.py で黄色14個の可視面（輪郭・凹凸）と照合し、楕円ドームより良く説明する候補だけ置換する判定にした結果 0/14（置換なし）。chain_up.py → chain_up_view.py で接触反力と体節重量を足首→膝→股関節・手首→肘→肩へ送る準静的計算を追加。全4推定で脚から骨盤への鉛直力は両足接地コマの中央値で体重の約31〜32%、肩での釣り合い残差の中央値は約3%（ともに合成ではなく各モデル単独、加速度なし）。Chrome verify_chain / verify_surface / verify_transfer / verify_yellow / test_rig.cjs 通過。
新しい動画2本（元の作業ツリー直下の 20261212_180849.mp4 163秒 / 20261212_182439.mp4 93秒、同じ壁）をアプリで解析: 720×1280 の VP9 WebM に変換し、`test-fixtures/private/new/pw.config.ts`（ポート4178）で e2e/pose-regression.spec.ts を実行、2026-12-13 22:12 JST。結果は test-fixtures/private/new/pose-results/。検出率 1.00 / 1.00、手 37 / 28、足 8 / 9、ムーブ 18 / 15、カメラ警告あり / あり。8等分コマの目視で腰・手首・足首は 8/8・8/8 とも正しい人の上。手足の移動数の正解は未作成（足は少なすぎる疑い）。eslint.config.js の ignores に test-fixtures/private を追加（lint 0件）。
新しい2本を 3D ビューアでも見られるようにした（test-fixtures/private/exp/3d/runs/180849・182439 の course.html。ヘッダの選択で元動画と切替）。課題色は 180849=緑（ユーザー確認済み）・182439=紫（自動判定）。広い画面用レイアウト（layout.py）を全ビューアに適用し、Orca 内蔵ブラウザの 1440×900 で表示・解析パネル・75秒シークを確認。実験環境の .venv を Python 3.14 に移行（Core ML だけ .venv311-coreml、3.15 は onnxruntime 未配布）。180849 の荷重以降は 3.14 で再計算。Chrome verify_runs.cjs と既存5種通過。
2026-12-14: 180849 の緑ホールドの取りこぼしを修正（route_mask_any.py の緑だけ彩度30・面積50以上に緩和）。接触区間の採用 95→161、触れたホールド 5→9（左パネルの暗い緑を含む）。フォーム診断を追加: diagnose.py（足とストレートアームの数値。肘150°以上＝伸ばす、0.33秒未満の離れは数えない）→ runs/<id>/form_notes.json（Claude が数値と動画を見て書いた文）。ビューアの UI は React + Astryx（meta/astryx 0.7.23, MIT）で作り直し、exp/3d/ui/（DESIGN.md・CLAUDE.md・AGENTS.md・skill・ESLint・Prettier）→ ui_apply.py で埋め込み。フォントは同梱で外部通信なし。headless Chromium と Orca（約620・905px幅）で表示・タブ・シークを確認。旧 verify_*.cjs は旧レイアウト前提で未更新・未実行。リポジトリの .claude/settings.json に superpowers（telemetry 無効）を追加。
### 決めたこと（方針。まだ実装していない）

- **スマホの複数レンズの視差は使わない**。レンズ間隔 1〜2cm・壁まで 4m だと、10cm 出たホールドで視差の差は約 0.13px（計算: Δd = f·B·ΔZ / Z²、f≈1,400px@1080p、B=1.5cm）。測れない。S24 で物理カメラを同時に開けるかも未確認
- 代わりに **登る前の「壁スキャン」**（壁から 3〜4m で 5〜10 秒横に歩いて撮る）で基線をメートル単位にする。同じ式で 1.5m 歩けば約 13px
- 複数画像の 3D は **Depth Anything 3**（DA3-SMALL・DA3METRIC-LARGE は Apache-2.0。DA3-LARGE は CC-BY-NC なので使わない）。Depth Pro 2 は[Core ML 版の条件](https://huggingface.co/apple/DepthPro2-coreml/blob/main/LICENSE)に従い個人の非商用研究に限定。製品開発は対象外
- 実寸の尺度は、APK なら **ARCore**（IMU 込みのカメラ位置と Depth API）で取るのが本命。PWA では使えない
- 人の写った動画は外に出さない。外に出すとしても壁スキャンのコマだけ（方針の変更はユーザー判断待ち）
- 狙う新しい指標: 手足の 3D 接触点、**腰と壁の距離**

### 役割分担の案

| どこで | 何を |
|---|---|
| S24（端末） | 2D 姿勢（GPU 化）、ARCore の壁スキャン、指標 |
| Mac（M1） | 当面はモデル比較の実験。良ければ Tailscale 経由の自分専用推論サーバー（後回しの処理向け） |
| クラウド GPU（Modal など） | 他人に配る段階になってから。費用は実測していない |

Raspberry Pi 4（このメモを書いた機械）は推論に使わない（4GB・アクセラレータなし）。

### 次の一手

1. 壁スキャン（横向き推奨）とハリボテ1つ・ホールド2〜3個の出っ張りの実測値が揃ったら、画角・焦点距離・実寸尺度を合わせ、壁領域と測定点を指定して誤差（cm）と壁面残差の標準偏差を計算する。現状のスクリプトは推論と保存まで。
2. **A: 端末推論の GPU 化（1 PR）**: `src/pose/yolo.ts:23,29` と `src/pose/depthWorker.ts:21,47` は `onnxruntime-web/wasm`・`numThreads = 1`・`executionProviders: ['wasm']`。WebGPU EP を先に試し、使えなければ wasm に戻す。S24 の Chrome と APK（WebView）で解析時間を前後比較する（WebView の WebGPU 対応は資料で未確認）
3. S24 実機で、物理カメラの一覧（`CameraCharacteristics` の logical multi-camera）と ARCore Depth API の対応を確認する
4. NPU（ORT の QNN EP / LiteRT）は 2 の結果を見てから。APK・Snapdragon 限定になる

### 判断待ち（ユーザー）

- 「動画やユーザーデータを外部に送らない」を「壁スキャンのコマだけ、選んだ人だけ」に緩めるか
- 撮影手順に壁スキャンを足してよいか
- 壁スキャン動画とメジャーの実測（ユーザーに依頼済み。置き場所は `test-fixtures/private/`）

## 前回までの記録（2026-10-18: Claude Code・夜間の自律作業）

### Capacitor 9 への更新（ブランチ `claude/capacitor-9`、2026-12-13 Claude Code）

- Dependabot の #52（android 9）と #53（share 9）が別々に来て、core / cli / filesystem が 8 のままのため `npm ci` が peer の衝突で全ワークフロー失敗。@capacitor/* をまとめて 9 に上げる PR で置き換える（#52・#53 は閉じていない）
- `npx cap migrate` で Android 側を更新（AGP 9.4.1、Gradle 9.8.2、compile/targetSdk 37、minSdk 26、Cordova 用の行の削除、edge-to-edge）。release の `minifyEnabled` は false のまま（R8 は実機で試してから）。Gradle wrapper の jar は Java がない環境なので再生成していない
- Capacitor 9 は Node 24 以上が必要なので、ワークフローの node-version を 24 に。Dependabot に `@capacitor/*` のグループを追加し、Gradle 9 の major を止めていた ignore を外した
- 最後に通したチェック（手元、Raspberry Pi）: npm ci・lint・typecheck・test（108 件）・build・`npx cap sync android`。APK のビルドは CI の Android APK に任せる。実機での確認（共有シートでのバックアップ書き出し、画面の上下の余白）はまだ

### 追う人の取り違え（#34、マージ済み。ブランチ `claude/fix-climber-tracking-e73faf`。最後に通したチェック: lint・typecheck・test・build・e2e @pose（garrett / eric）、2026-10-18 13:20 JST）

- 原因: YOLO は見失ったとき確からしさ最大の人を選び、以後は前のコマの近くだけを見る。手前を横切った人・ビレイヤー（大きく写るので確からしさが高い）に一度乗り移ると戻らない
- 修正: 体が画面の下・左右の縁で切れている人の確からしさを 0.3 倍して選ぶ（`src/analysis/person.ts`）。追っている人が縁で切れていたら 5 コマに 1 回画面全体から探し直す（`src/pose/yolo.ts`）。縁の判定だけでは sample2 / lead1 とも変化なし、探し直しを足して効いた
- 測り方: `e2e/pose-regression.spec.ts`（タイムアウトだけ延ばした手元の写し）で解析。正しい人は 8 等分のコマに腰・手首・足首を描いて目視。修正前 = main（92ad664）のビルド
- 結果（正しい人 /8、検出率、手、足）: sample0 8→8・0.99・12/11 で変化なし、sample1 6→6 で変化なし（見失いの 2 コマはオーバーハング）、sample2 **2→7**・0.63→0.80・手 3→3・足 1→6、sample3 8→8・1.00・5/7 で変化なし、sample_lead1 **1→7**・0.52→0.86・手 12→16・足 9→29（足は多すぎる疑い。目視の正解なし）
- 回帰: garrett / eric は期待範囲内（garrett 0.99・5/11、eric 0.95・13/12）
- sample2 / lead1 の修正後の値は、選び方が同じでデバッグ出力を足したビルドで測った。指標は保存したトラックを `analyze` にかけ直して出した（修正前のトラックで、アプリ上の値と一致することを確認）
- 注意: `playwright.config.ts` は `reuseExistingServer`。並行で動く別セッションと同じポートを使うと、そのセッションのビルドで計測してしまう

### 夜間の PR（#24〜#32 はすべて main にマージ済み）

| PR | 内容 | 確認 |
|---|---|---|
| #24 | ホールド検出で縦横比 5 超の細い帯を除く | CI 全通過 |
| #25 | バックアップ取り込みで姿勢データの形と上限を検証（fps・寸法・33 点・visibility・時刻順・camera 長） | CI 全通過 |
| #26 | 検出率が低いときは撮り直しの案だけを出す | CI 全通過。ランダム欠落 40 件のテスト |
| #27 | 静止・手足の移動を、カメラのずれを打ち消してから数える | CI 全通過。合成パン 20 件で補正あり＝一致、補正なし＝崩れる |
| #28 | 手足の静止判定を線形時間に | 実トラック 3＋合成 60 件で出力が完全一致。15,130 コマ: 2,530 ms → 93 ms（vitest 内の `analyze`） |
| #29 | 解析中に残り時間の目安 | マージ済み |
| #30 | 接触を外接枠までの距離で判定 | garrett で 14 → 12 件。落ちた接触と経路の破片を目視で確認 |
| #31 | タップ領域 44px・文言 | ローカル e2e 4 件通過 |

- #24 と #30 は同じ破片（細い帯）を別の面から除くもの。両方入っても矛盾しない
- 動画（`test-fixtures/private/web/` の w1・w2）は push していない。評価キットとユーザーの a / b は未入手
- 夜間に追加で使ったローカルの道具（コミットしていない）: `test-fixtures/private/exp/`（視差の実験、ホールド検出の枠描画）

### 強い傾斜の下で人を見失う（#35、ブランチ `claude/fix-overhang-detection-094675`、2026-10-18 Claude Code）

- 変更: MediaPipe も YOLO の追跡も見失ったコマだけ、直前に分かっている姿勢の外接枠 ×1.5 を約 3 倍に拡大して YOLO で探し直す（`YoloTracker.search` / `crop.ts` の `searchBox`。直前の姿勢から 30 コマ以内）。追跡の状態は変えない
- 原因（Node + onnxruntime-web で sample1 の 17.5〜23 秒を 2 コマおきに 42 コマ調べた）: YOLO が人を見つけられていない。体を丸めた人（約 100px）は、いつもの切り抜き（拡大 1〜1.7 倍）ではスコア 0.05 前後。160px を 480 に拡大で 30/42、128px を 384 で 38/42 がスコア 0.25 以上。画面全体 640 では 14〜16 秒の見えている場面でも検出なし。回転（90/180/270 度）は効かなかった
- 試して捨てたもの: (1) 追跡の中で探し直す（見失っても最後の位置を保つ）→ sample1 は 0.972 になったが eric が 0.951 → 0.891、手 13 → 6 に悪化。弱い候補が合成で正しい MediaPipe を上書きした。(2) それを MediaPipe が見失ったコマだけに絞る → sample1 が main と同じに戻った（YOLO の追跡は 14.5 秒で切れ、MediaPipe が見失う 17 秒には位置が残っていない）
- 測った数値（アプリ上、`e2e/pose-regression.spec.ts`、ポート 4177、2026-10-18 JST。前 = main）

  | 動画 | 生の時系列で姿勢のあるコマ | 18〜22 秒 | 指標の検出率 | 手 / 足 |
  |---|---|---|---|---|
  | sample1 | 0.758 → **1.000** | 3/61 → **61/61** | 0.758 → 0.776 | 9/11 → 9/11 |
  | eric / sample0 / sample3 | 変化なし | – | 0.951 / 0.987 / 1.000（同じ） | 13/12・12/11・5/7（同じ） |

  - eric・sample0・sample3 は全コマで腰の位置まで main と一致。garrett と eric の回帰（expected.json）は通過
  - 目視（N=8 の等分コマ）: sample1 は main 6/8 → 8/8 が人の上。欠落区間を等間隔に 12 コマ拡大して見ると 12/12 が人の体の上。ただし関節の割り当ては粗い（肩と腰が重なる、足首が胴の上に来る）
  - 指標の検出率が少ししか上がらないのは、拾った姿勢の多くを `isImplausible` が捨てるため（胴長が基準の半分未満。奥向きに縮んで写る体勢）。手足の移動数は変わらない
  - 処理時間: sample1 のテスト全体で main 127 / 125 秒 → 135 / 134 秒（2 回ずつ）
- 次の一手: 傾斜の下の姿勢を指標に使うなら、`isImplausible` の胴長の下限を見直す（関節の精度が粗いので、手足の移動数が崩れないことを目視の正解で確かめてから）。sample1 の手足の正解はまだない

### カメラの動きの警告（#33、マージ済み。ブランチ `claude/fix-camera-warning-608aa3`）

- 変更: 解析前の判定を「8 コマのずれの最大値 > 0.08」から「中央値 > 0.10」に（`medianCameraShift`）。`trackCamera` / `stabilize` は変えていないので、`PoseTrack.camera` と、それを使う指標・3D 表示は変わらない（sample0・sample3 の記録済みのずれの範囲が main と同じ値: dx 7.8 / dy 2.6 %、dx 7.0 / dy 9.2 %）
- 原因: 「人の動きを壁の動きと取り違えている」仮説は外れ。壁を 24px の区画に分けて区画ごとにずれを探した中央値（240px 幅、24 コマ）は、今の推定と ±1px で一致した。sample0 は実際にゆっくり 8% ほど横にずれている（上下左右の区画で同じずれ＝平行移動）。最大値で見ていたので、手持ちのゆっくりしたずれや、撮り終わりの持ち上げ（sample2 の最後の 25%）で 0.08 を超えていた
- 正解（目視＋区画ごとのずれ、N=9）: 追いかけ撮り＝w1・w2・eric・sample_lead1。それ以外（garrett・sample0〜3）は全体が写り続ける手持ち／固定。sample3 は登っている間に上下に ±9% 揺れるが追いかけてはいない、という判断（ここは見方が分かれうる）
- 結果（中央値、ffmpeg で 96px に縮めた 8 コマで計算）: 追いかけ撮り 0.125〜0.163、それ以外 0.015〜0.073。正解との一致は main 7/9 → 9/9（sample3 を「動いている」と数えると 8/9 → 8/9）
- アプリ上（Playwright `@pose`、ポート 4176、YOLO あり）: eric true・garrett false（expected どおり）、sample0〜3 すべて false、w1・w2 true。sample_lead1 は解析が 10 分を超えて `waitForURL` がタイムアウト（カメラとは無関係）。警告画面だけを見る一時テストで camera true を確認
- 確認: lint / typecheck / test（99 件）/ build 通過

### 測った数値（アプリ上、Playwright の `@pose` で解析。w1: 204×360 の室内ボルダリング 46 秒、w2: 1080p の室内壁 26 秒。出典は Wikimedia Commons。2026-10-18 01:10 JST、YOLO モデルの有無で比較）

| 動画 | モデル | 検出率 | 手 | 足 | ムーブ |
|---|---|---|---|---|---|
| w1 | MediaPipe のみ | 0.96 | 15 | 22 | 12 |
| w1 | + YOLO | 0.95 | 16 | 24 | 12 |
| w2 | MediaPipe のみ | **0.47**（後ろ向き・小さい場面で途切れる。`capture` 助言が出ていた） | 9 | 10 | 4 |
| w2 | + YOLO | **1.00** | 15 | 21 | 7 |

- N は 2 本。目視の正解は付けていないので、手足の移動数の正しさは未確認（検出率の改善だけが確かな結果）
- 手ぶれ視差でホールドの出っ張りを出す実験: w2 で、壁の動きを引いた残りは全体の約 1%、前半・後半の傾きマップの相関は −0.31。信号なし。回転が主で平行移動が小さいため。やらない

### 判断待ち

- Claude Security の差分スキャン（#25 は取り込み処理の変更。差分は目視確認済み）
- ユーザーの動画をテスト用データとしてリポジトリに入れてよいか（今は入れていない）

### 次の一手

1. 評価キット・a / b が来たら、上の表を a / b でも測る
2. ホールドの種類の推論は、今の保存形式（中心・外接枠・面積のみ）では根拠が弱い。輪郭・向きを保存する変更を先にやる
3. 3 次元: 凹凸の高さが画像ごとの正規化で、画像間で比べられない（`relief.ts`）。測り方を決めてから
4. #27 は camera 付きの実トラックで評価する（今の `test-fixtures/tracks/*.json` には camera がない）

### 精度改善の状況

ユーザーの実際の登攀動画 2 本で測った（手元のみ。動画はリポジトリに入れない）。

- 動画 a: 紫の課題。19 秒。人が画面に小さく写る。壁が暗い灰色で、服は黒
- 動画 b: ピンクの課題。47 秒。カメラを手で持って追いかけている

| 指標 | a | b |
|---|---|---|
| 姿勢の検出率（いずれかの人を検出したコマ） | 45% | 100% |
| 正しい人を検出したコマ（腰が目視の位置から 8%×6% 以内） | **7%** | 89% |
| 手の移動数（目視の範囲） | 1（6〜8） | 11（8〜14） |
| 足の移動数（目視の範囲） | 2（7〜10） | 11（10〜18） |
| 課題の再現率（目視で数えた手足の接触を拾えた割合） | **0/4** | 3/4 |
| 接触の適合率（拾った接触のうち正しいもの） | – | **7/16 = 44%** |

分かった原因:

1. **a は人の検出に失敗している**（主因）
   - 全身が画面の 15% 程度と小さいため、MediaPipe が人を見つけられない。
   - 1〜7 秒は壁のホールドの塊を人と誤検出し、VIDEO モードがそれを追い続けた。
   - 8〜17 秒は検出なし。
   - 全体を 1 枚で IMAGE モードにかけても、検出は 0 だった。
2. **b はカメラが動くので、手足とホールドの位置がずれる**
   - 手持ちで追いかけて撮っているため、映る範囲が上下に最大で画面の約 14% 動く。
   - ホールドは 1 コマ（壁の写真）の座標なので、足の接触が別のホールドに付く。
3. 歩いて壁に近づく場面（登る前）にも、接触を拾ってしまう

打ち手と結果:

1. **カメラの動きの補正**（実装済み）
   - 解析中にコマごとの壁のずれを記録する（`PoseTrack.camera`）。`src/analysis/camera.ts` の `trackCamera` / `stabilize` で行う。
   - 課題の 3D 表示では、手足を壁の写真のコマの座標に直してから接触を判定する。
   - b の目視の正解と比べた結果（記録済みの姿勢にずれを当てて、手元で計算）:
     - 課題の再現率: 4/5 → **5/5**
     - 接触の適合率: 62% → **86%**
     - b の正解には、目視で確認した「左足をハリボテに乗せている」区間を足してある。
   - アプリ上で再計測しても同じ値になった（Playwright で b を解析。`camera` は 701 コマすべてで記録されていた）。
   - b の手と足の移動数は、補正の前後で変わらない（11 / 11）。補正は課題の 3D 表示にだけ使っている。
2. **a の人の検出**（YOLO-pose を組み込み済み。アプリ上での再計測はまだ）
   - 手元の検証（python + onnxruntime、YOLO11n-pose、人の周りを 320 で切り抜く方式）では、MediaPipe と合わせると次のようになった。

     | 動画 | 手の移動数（目視） | 足の移動数（目視） |
     |---|---|---|
     | a | **5**（6〜8） | **7**（7〜10） |
     | b | 11（8〜14） | 9（10〜18） |
     | garrett | 5（5〜8） | 10（8〜11） |
     | eric | 13（12〜16） | 13（10〜15） |

     - a の正しい人の割合は、7% から **96%** になった。
     - YOLO だけだと、eric（強い傾斜で、腕を上げた体勢）の検出が 74% に落ちる。そのため MediaPipe と合わせる形にした。
   - 以下は MediaPipe だけで試していた時の記録:
   - 次のどれでも、登っている間の人をほとんど検出できなかった（6 コマ中 0〜2）。
     - 人の周りの切り抜き
     - タイル探索
     - 信頼度の下限を 0.2 に下げる
     - 明るさ補正
     - full モデル
   - MediaPipe の人の検出は顔を手がかりにする。a は後ろ向きで、黒い服で暗い壁の前にいる。
   - MoveNet（`@vladmandic/human-models` の thunder / lightning）も、スコア 0.1 未満でほぼ当たらなかった。
   - 次の候補: 顔に頼らないモデル（RTMO / RTMPose、Apache-2.0）を onnxruntime-web で動かす。ただし、この環境からはモデルを取得できない（download.openmmlab.com、huggingface.co がブロックされている）。
3. 登り始める前の接触は、b では登り始めの手（ハリボテ）と区別しにくい。今は除いていない

再現手順:

1. 動画を `test-fixtures/private/`（.gitignore 済み）に置く。
2. ヘッドレス Chromium は H.264 を再生できないので、WebM に変換する。

   ```
   ffmpeg -i in.mp4 -an -c:v libvpx-vp9 -b:v 3M -deadline realtime -cpu-used 8 out.webm
   ```

3. アプリで解析し、`__crimbLastTrack` / `__crimbLastAnalysis` を保存する。Playwright で行う。
4. 目視の正解と比べる。

### 判断待ち

- Claude Security の差分スキャンを回すか（時間とトークンを使う。ユーザーの了承が必要）
- ユーザーの動画をテスト用データとしてリポジトリに入れてよいか。今は入れていない（公開リポジトリのため）

### 次の一手

1. **a / b の再計測（YOLO 入り）**
   - 評価キットの README.md の手順 1〜3 を行う。
   - 上の表と、`精度改善の状況` の見込みの表（python で測ったもの）を、アプリで測った値に置き換える。
   - 測り方も書く。
2. **ホールド検出の精度**（1 タスク = 1 PR）
   - 先に正解を作る: 評価キットの手順 4（`holds_gt.json`）。
   - そのうえで、今の見逃しと誤検出を測る。
   - 打ち手の候補（`src/analysis/route.ts` の `findHolds`）。測って効いたものだけ入れる:
     - 1 つのホールドが細切れになる。前の計測では、a の紫で 25×4px のふちの帯が別のホールドになっていた。近い塊をまとめ、細い帯（縦横比が極端なもの）を除く。
     - 色の基準が、タップした周り 5×5 の平均になっている。これを、タップした塊全体の色の分布（中央値と広がり）に変えて、許容幅を決める。
     - 画面の縁に接する塊を一律に捨てているので、縁で切れたホールドを落とす。壁の面かどうかは大きさで分ける。
     - 体で隠れたホールド: 複数のコマで拾い、`PoseTrack.camera` のずれで写真のコマの座標に直して合わせる。人の外接枠の中は使わない。
   - 単体テストは `route.test.ts` に合成画像で書く。
3. **3 次元の再構築**（ホールドの後。別の PR）
   - 今の仕組み:
     - 壁の凹凸は、押したときだけ Depth Anything V2 Small で推定する（`relief.ts` / `depth.ts`）。モデルは huggingface.co から取る。
     - ホールドの出っ張りは、大きさから付けた見た目の値（`Route3D.tsx` の `depth`）。
   - 候補:
     - 凹凸があるときは、ホールドの出っ張りを凹凸の値から取る。
     - 平面の当てはめを、ホールドの画素を除いて行う（今は残差の中央値で分けている）。
     - 壁の傾きを、選んだ角度だけでなく奥行きの傾きからも出せるか確かめる。
   - 正解がないので、測り方を先に決める。例: b のハリボテ（大きい立体）がホールドより高く出るか、壁の面が平らか（ホールドの外の残差のばらつき）。
4. a の人の検出が YOLO でも足りなければ、RTMO / RTMPose（Apache-2.0）を試す。正解は評価キットの `gt_a.py`
5. 動きの指標（手足の移動・静止）にもカメラの補正を使うか検討する。手持ちで追いかけた動画では、止まっている手足が動いて見える。garrett / eric / abhi の回帰で悪化しないことを確かめてから入れる
