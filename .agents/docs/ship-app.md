# Kế hoạch đóng gói MyRAG thành Local Web App

- **Ngày:** 2026-11-30
- **Trạng thái:** Đã chốt phương án, chưa bắt đầu implementation
- **Phạm vi release đầu:** Windows và macOS
- **Ngoài phạm vi release đầu:** Linux, native UI rewrite, cloud sync mới, multi-user, auto-update phức tạp
- **Nguồn quyết định:** yêu cầu của Shinn; kiến trúc tại `discuss3.md`; rà soát code hiện tại của BE Dev và FE Dev

## 1. Tóm tắt điều hành

MyRAG sẽ được phát hành như một **local web app tự chứa runtime**. User cài một lần, bấm biểu tượng MyRAG, launcher tự chạy backend trên `127.0.0.1`, mở trình duyệt vào localhost và quản lý vòng đời process.

Không yêu cầu user cài Python, Node.js hoặc Docker. Không viết lại frontend thành native app.

Kiến trúc chốt:

```text
MyRAG installer
├── MyRAG launcher/supervisor
├── FastAPI backend executable
├── Frontend production static assets
├── SQLite + sqlite-vec
├── DuckDB
├── Runtime config không nhạy cảm
└── OS keychain adapter cho 3 API key

User bấm MyRAG
        ↓
Launcher start backend trên 127.0.0.1:port động
        ↓
Backend health check pass
        ↓
Launcher mở browser tại localhost
        ↓
FastAPI phục vụ frontend static và API cùng origin
```

## 2. Quyết định đã chốt

### 2.1. Mô hình runtime

Chọn **một backend FastAPI phục vụ cả API và frontend static**.

Lý do:

- Không cần đóng gói Node.js hoặc chạy thêm Next.js server.
- Không cần proxy `localhost:3000` sang `127.0.0.1:5055` trong bản phát hành.
- Loại bỏ CORS và khác biệt port trong production local app.
- Giữ nguyên API, SSE, SQLite, DuckDB và business logic hiện tại.
- Launcher chỉ cần giám sát một backend child process.

Frontend hiện có Next API route tại `frontend/src/app/api/chat/stream/route.ts`. Route này là proxy dev/runtime, không chạy được trong static export. Phase packaging phải chuyển client chat stream sang gọi trực tiếp endpoint backend cùng origin, sau đó bỏ route proxy khỏi build static.

**Fallback có điều kiện:** nếu spike static export phát hiện một tính năng bắt buộc không tương thích, dùng Next standalone server kèm Node runtime được bundle trong installer. Không chuyển fallback thành scope mặc định trước khi có bằng chứng.

### 2.2. Ba role model

Giữ tách biệt tuyệt đối ba role:

| Role | Default model | Default base URL | Secret key |
|---|---|---|---|
| LLM / System Two | `deepseek/deepseek-v4.1-flash-1017` | `https://openrouter.ai/api/v1` | `LLM_API_KEY` |
| System One / Decision | `cloudflare/clef-flash` | `https://openrouter.ai/api/v1` | `DECISION_MODEL_API_KEY` |
| Embedding | `baai/bge-m3` | `https://openrouter.ai/api/v1` | `EMBEDDING_MODEL_API_KEY` |

Default hiện được kiểm tra tại `myrag/config.py:10-45`.

UI cho phép:

- Chọn model từ preset list.
- Nhập model ID tùy chỉnh khi cần.
- Chỉnh base URL.
- Nhập, thay đổi hoặc xóa từng API key độc lập.
- Khôi phục default cho từng role.
- Test kết nối từng role bằng thao tác explicit của user.

Đổi role A không được đổi, fallback hoặc ghi đè role B/C.

### 2.3. Secret storage

API key không lưu trong:

- SQLite hoặc `app_settings`.
- `runtime_config.json`.
- `.env` được sinh bởi installer.
- `localStorage`, `sessionStorage`, URL hoặc query string.
- Command-line arguments.
- Log, telemetry, exception, screenshot hoặc build artifact.
- Prompt, context, citation, memory hoặc bất kỳ request chat nào gửi cho AI.

API key lưu bằng OS-native keychain thông qua adapter thống nhất:

- Windows: Windows Credential Manager/DPAPI-backed provider.
- macOS: Keychain.

Dùng một thư viện keyring đã kiểm tra hỗ trợ hai OS, hoặc adapter native tương đương nếu dependency đó không đáp ứng được packaging. Không dùng plaintext fallback âm thầm. Nếu keychain không hoạt động, app báo lỗi rõ và không lưu key.

UI chỉ nhận response dạng:

```json
{
  "key_configured": true
}
```

Không có endpoint nào trả raw key hoặc masked raw key. Trạng thái mask chỉ là `Đã cấu hình` / `Chưa cấu hình`.

### 2.4. Local Vault

User chọn Local Vault trong Settings.

- Bản packaged local app có nút `Chọn thư mục trên máy...`.
- Backend gọi native folder-picker adapter trên chính máy host.
- Có ô nhập path thủ công làm fallback.
- Chỉ cho phép chọn thư mục tồn tại, là directory, đọc được và không thoát khỏi root sau canonicalization.
- Không sửa, di chuyển, xóa hoặc tạo file trong Vault.
- Đổi Vault không tự động trộn index cũ với Vault mới.
- Nếu sync/index/chat writer đang chạy, request đổi Vault trả `409` và giữ nguyên cấu hình cũ.
- Sau khi đổi Vault, app restart có kiểm soát; index provenance được kiểm tra trước khi dùng lại.

Web browser thuần không được coi là native picker. `showDirectoryPicker()` và `webkitdirectory` không cung cấp contract absolute OS path ổn định cho backend.

## 3. Hiện trạng code và khoảng trống

### 3.1. Backend

Đã có nền tảng:

- `myrag/config.py`: tách ba role key/base URL/model; default Vault `./data/vault`, index `./.myrag_index`.
- `myrag/api/dependencies.py:40-150`: `build_default_container()` inject adapter riêng cho LLM, System One và Embedding; container tạo một lần lúc startup.
- `myrag/api/routers/settings.py:20-95`: GET Settings không trả raw key, chỉ trả model/base URL và boolean configured.
- `myrag/api/schemas.py:177-220`: `SettingsResponse` đã có dữ liệu non-secret; `SettingsUpdateRequest` chưa nhận model/base URL/key/Vault.
- `myrag/ingest/vault_sync.py`: connector đọc Vault và có kiểm tra root/path safety.
- `myrag/api/main.py`: bind/auth/CORS/health lifecycle hiện tồn tại nhưng default CORS còn hướng tới port dev.

Khoảng trống phải xử lý:

1. Runtime config store cho model, base URL, Vault và secret reference.
2. OS keychain adapter.
3. Atomic update và rollback khi lưu một phần thất bại.
4. Restart/rebind container sau thay đổi config.
5. Native folder picker.
6. Local launcher/supervisor và single-instance lock.
7. FastAPI static serving frontend.
8. Port động và discovery URL.
9. Packaged app data path theo OS.
10. Build/installer/signing cho Windows và macOS.

### 3.2. Frontend

Đã có:

- `frontend/src/components/SettingsDialog.tsx:77-547`: Settings hiện có memory, budget, Vault read-only và badge trạng thái 3 key.
- `frontend/src/lib/api.ts:323-355`: types có model/base URL/configured boolean nhưng payload update còn giới hạn runtime preference.
- `frontend/next.config.ts:13-21`: rewrite `/api/*` tới `INTERNAL_API_URL`, phù hợp dev nhưng không cần trong same-origin packaged mode.
- `frontend/src/app/api/chat/stream/route.ts`: proxy SSE server-side cần thay bằng direct backend call khi static export.

Khoảng trống phải xử lý:

1. Form Vault picker/path.
2. Form ba role model/base URL/API key.
3. Semantics rõ cho key: giữ nguyên, thay mới, xóa.
4. First-run onboarding khi thiếu Vault/key.
5. Hiển thị restart-required/restarting.
6. Không lưu key ở browser storage.
7. Error message thân thiện, không hiển thị exception chứa secret.

## 4. Contract cấu hình và API

### 4.1. GET Settings

Mở rộng `GET /api/settings` trên contract hiện có. Response chỉ gồm non-secret:

```json
{
  "vault_dir": "C:/Users/user/MyVault",
  "llm": {
    "model": "deepseek/deepseek-v4.1-flash-1017",
    "base_url": "https://openrouter.ai/api/v1",
    "key_configured": true
  },
  "system_one": {
    "model": "cloudflare/clef-flash",
    "base_url": "https://openrouter.ai/api/v1",
    "key_configured": true
  },
  "embedding": {
    "model": "baai/bge-m3",
    "base_url": "https://openrouter.ai/api/v1",
    "key_configured": true
  },
  "restart_required": false
}
```

Không đổi tên field cũ nếu không cần. Có thể giữ các field flat hiện tại để giảm breaking change, rồi bổ sung object role nếu FE cần.

### 4.2. PUT Settings

Mở rộng `PUT /api/settings` với payload nested theo role và Vault:

```json
{
  "vault_dir": "C:/Users/user/MyVault",
  "llm": {
    "model": "deepseek/deepseek-v4.1-flash-1017",
    "base_url": "https://openrouter.ai/api/v1",
    "api_key_action": "unchanged"
  },
  "system_one": {
    "model": "cloudflare/clef-flash",
    "base_url": "https://openrouter.ai/api/v1",
    "api_key_action": "replace",
    "api_key": "<chỉ tồn tại trong request này>"
  },
  "embedding": {
    "api_key_action": "clear"
  }
}
```

Semantics:

- `unchanged`: không đụng key hiện tại.
- `replace`: validate rồi ghi key mới vào keychain.
- `clear`: xóa key role đó.
- Không dùng chuỗi rỗng để suy luận ý định.
- Nếu validate hoặc ghi keychain thất bại, không commit config partial.
- Response không echo body raw key.
- Sau khi lưu model/base URL/key/Vault, trả `restart_required: true` nếu container chưa rebind ngay.

### 4.3. Validation

Backend phải validate tại trust boundary:

- Model ID không rỗng, giới hạn độ dài, không chứa control character.
- Base URL dùng scheme hợp lệ; không có userinfo, fragment hoặc query chứa credential.
- HTTPS bắt buộc với remote provider; `http://127.0.0.1` chỉ cho local development/provider explicitly allowed.
- Không fallback sang role khác khi key thiếu hoặc provider lỗi.
- Vault path canonicalize; reject file, missing path, unreadable path, symlink escape.
- Không log giá trị payload nhạy cảm.

### 4.4. Test provider

Thêm endpoint explicit, ví dụ `POST /api/settings/test-provider`:

- Nhận role đã chọn hoặc test config chưa lưu.
- Có timeout hữu hạn.
- Không gửi prompt/document của user.
- Không tự chạy khi mở Settings.
- Không lưu key nếu chỉ test.
- Trả typed result `ok`, `error_code`, `message` đã redact.
- Không làm đổi model/key của role khác.

### 4.5. Native Vault picker

Thêm endpoint local-only, ví dụ `POST /api/settings/pick-vault`:

- Chỉ hoạt động khi `remote_access_mode == local_only`.
- Chỉ chấp nhận request từ loopback/same-origin session.
- Windows dùng native folder dialog adapter.
- macOS dùng native folder dialog adapter.
- Cancel trả kết quả phân biệt với lỗi và không đổi path.
- Sau khi chọn, backend vẫn validate path; không tin path do UI tự gửi.

Nếu packaged process không phù hợp để mở dialog, launcher cung cấp picker helper và trả kết quả qua local authenticated IPC. Không dùng path qua command-line nếu path có thể chứa secret-like data; quote/encode đúng theo OS.

## 5. Runtime config, data path và lifecycle

### 5.1. Data directory

Installer không ghi dữ liệu user vào thư mục cài đặt.

| Loại | Windows | macOS |
|---|---|---|
| Runtime config | `%APPDATA%\\MyRAG` | `~/Library/Application Support/MyRAG` |
| Index/cache/SQLite/DuckDB | app data bên trên | app data bên trên |
| Log | app data bên trên | app data bên trên |
| Vault | path user chọn | path user chọn |

Cấu hình non-secret dùng file/config store atomic trong app data. SQLite vẫn là nguồn dữ liệu nghiệp vụ/index theo kiến trúc hiện tại; không đưa API key vào SQLite.

### 5.2. Startup

Launcher:

1. Lấy single-instance lock.
2. Tạo app data directory.
3. Đọc runtime config non-secret.
4. Khởi chạy backend executable trên loopback và port động.
5. Truyền port/config reference qua environment hoặc file non-secret; không truyền API key qua args/env nếu keychain adapter có thể đọc trực tiếp.
6. Poll health endpoint với deadline hữu hạn.
7. Mở browser vào URL local.
8. Theo dõi child process và ghi log đã redact.

Backend:

- Bind `127.0.0.1`, không bind `0.0.0.0` mặc định.
- Đọc key từ keychain trong adapter.
- Build `AppContainer` từ config snapshot.
- Chỉ start chat/sync khi dependencies sẵn sàng.
- Trả health/readiness rõ ràng.

### 5.3. Shutdown và restart

- Đóng launcher gửi graceful shutdown.
- Chờ backend dừng trong timeout.
- Nếu timeout, terminate process tree có kiểm soát.
- Không để child process mồ côi.
- Khi user lưu provider/Vault config, ghi config atomic trước, sau đó launcher restart backend.
- Nếu startup bằng config mới thất bại, rollback config snapshot và khởi động lại config cũ.
- Không đổi Vault giữa job đang ghi index.

## 6. Frontend static migration

### Phase FE

1. Thêm static export mode và kiểm tra build trên Windows.
2. Chuyển chat SSE từ `/api/chat/stream` proxy sang backend same-origin.
3. Bảo toàn `Authorization`, `Accept: text/event-stream`, timeout và no-buffer headers.
4. FastAPI mount static assets và fallback route cho frontend.
5. Giữ dev mode hiện tại không phá `next dev`/rewrite.
6. Thêm Settings form theo contract mới.
7. Thêm first-run onboarding.
8. Thêm trạng thái `Đang khởi động`, `Đang áp dụng cấu hình`, `Cần khởi động lại`, `Không thể khởi động`.

Acceptance:

- Static production build không cần Node runtime trên máy user.
- `GET /api/settings`, `PUT /api/settings`, Vault tree, chat SSE và citation preview cùng origin hoạt động.
- Không hard-code `:3000` hoặc `:5055` trong packaged artifact.
- Dev proxy vẫn hoạt động riêng trong development.

## 7. Packaging và installer

### 7.1. Build artifacts

Dùng build reproducible, lock dependency và tạo artifact riêng:

- Windows x64.
- macOS Apple Silicon (`arm64`).
- macOS Intel (`x86_64`) nếu còn duy trì hỗ trợ Intel.

Backend executable phải include và kiểm thử các native/runtime dependency hiện có: `sqlite-vec`, DuckDB, PyMuPDF, migrations và static frontend assets.

Không đóng gói:

- Vault thật.
- Index/cache cá nhân.
- `.env` hoặc API key.
- Model cache lớn.
- Secret của CI/developer.

### 7.2. Installer

- Windows: signed installer, shortcut Start Menu/Desktop tùy chọn, uninstall sạch nhưng không xóa Vault.
- macOS: signed/notarized `.dmg` hoặc `.pkg`, hướng dẫn quyền truy cập thư mục nếu Gatekeeper/TCC yêu cầu.
- Installer chạy không cần Python/Node/Docker.
- Cài đặt idempotent; chạy lại không nhân đôi service/shortcut hoặc làm mất config.
- Installer không tự chạy indexing hoặc gọi model.

### 7.3. One-command distribution

Phát hành command bootstrap theo OS để user tải và cài installer đã ký:

- Windows: PowerShell installer command.
- macOS: shell installer command.

Command phải:

1. Tải artifact đúng OS/architecture.
2. Kiểm tra HTTPS, checksum và chữ ký release.
3. Không pipe nội dung mạng thẳng vào shell nếu chưa xác minh.
4. Không yêu cầu hoặc gửi API key.
5. Báo rõ đường dẫn log khi cài thất bại.

URL release host và tên package manager chưa chốt trong tài liệu này vì repo hiện chưa có remote/release registry. Đây là dependency phát hành, không chặn thiết kế runtime.

## 8. Phân phase và ownership

### Phase 0 — Spike packaging, không đổi business logic

**Owner:** TechLead + BE Dev + FE Dev

- Xác nhận Next static export.
- Xác nhận FastAPI static serving.
- Build thử backend executable trên Windows.
- Kiểm tra `sqlite-vec`, DuckDB, PyMuPDF, migration.
- Nếu static export fail do blocker thật, ghi evidence và kích hoạt fallback standalone.

**Exit:** có artifact chạy local, mở browser, health pass, chưa cần installer public.

### Phase 1 — Runtime config và secret boundary

**Owner:** BE Dev

- Runtime config store atomic.
- OS keychain adapter Windows/macOS.
- Contract model/base URL/Vault/key action.
- Validation và typed errors.
- Restart/rebind hoặc supervisor rollback.
- Test không lộ key trong response/log/DB/args/env/context.

**Exit:** backend test chứng minh ba role độc lập và restart nhận config mới.

### Phase 2 — Settings UI và Vault picker

**Owner:** FE Dev + BE Dev

- Settings form.
- Native picker.
- First-run onboarding.
- Test-provider action.
- Key state chỉ configured/unconfigured.
- UX cho restart và lỗi path.

**Exit:** user cấu hình được Vault và cả ba role từ UI, reload vẫn giữ trạng thái, raw key không quay lại browser.

### Phase 3 — Launcher/supervisor

**Owner:** BE Dev

- Single instance.
- Dynamic port.
- Health/readiness deadline.
- Browser auto-open.
- Graceful shutdown.
- Child process cleanup.
- Safe logs.

**Exit:** bấm shortcut mở được app; đóng app không còn backend orphan.

### Phase 4 — Installer và release pipeline

**Owner:** TechLead + BE Dev

- Windows installer.
- macOS arm64 installer.
- macOS x86_64 nếu giữ support.
- Signing/notarization.
- Checksum/release manifest.
- One-command bootstrap.
- Uninstall/config preservation.

**Exit:** cài sạch trên từng OS/architecture trong release matrix.

### Phase 5 — QA release gate

**Owner:** QA

- Test trên máy sạch, không có Python/Node/Docker.
- Test first-run, restart, crash recovery.
- Test Vault path Unicode, khoảng trắng, ổ đĩa khác, symlink escape và quyền đọc.
- Test ba provider độc lập, key sai/thiếu, đổi key, xóa key.
- Test chat SSE, citation preview, XLSX preview, sync/index.
- Test app close/launch lại và rollback startup failure.
- Scan artifact và log để xác nhận không có secret.

## 9. Acceptance criteria release đầu

### User experience

- User cài bằng một command bootstrap hoặc installer release tương ứng.
- User không cần cài Python, Node.js hoặc Docker.
- Bấm biểu tượng MyRAG tự mở browser localhost.
- Lỗi startup hiển thị hướng dẫn thân thiện, không yêu cầu đọc stack trace.
- App có onboarding khi chưa có Vault hoặc provider key.

### Vault

- Chọn thư mục bằng native picker trên Windows và macOS.
- Cancel không đổi cấu hình.
- Path sai/file/unreadable/symlink escape bị từ chối.
- Vault không bị app sửa/xóa/di chuyển.
- Đổi Vault khi job bận bị từ chối an toàn.

### Provider config

- Default đúng ba model và OpenRouter base URL hiện tại.
- Đổi model/base URL/key của role A không ảnh hưởng role B/C.
- Key sai không fallback sang role khác.
- User thay/xóa key được.
- GET Settings không trả raw key.

### Secret/privacy

- Không có API key trong UI response, browser storage, URL, CLI args, config plaintext, SQLite, logs, telemetry, prompt hoặc AI context.
- Key chỉ đi từ UI tới local authenticated endpoint để lưu vào OS keychain.
- Test provider không gửi tài liệu hoặc chat context.
- App chỉ bind loopback mặc định.

### Runtime/release

- Health check bounded.
- Port động không conflict.
- App close dừng backend.
- Crash/restart không để process orphan.
- Config update atomic, rollback được.
- Installer chạy trên máy sạch Windows và macOS.
- Code signing/notarization đạt trước public release.

## 10. Test matrix tối thiểu

| Area | Windows 10/11 x64 | macOS arm64 | macOS x86_64 |
|---|---:|---:|---:|
| Cài mới từ máy sạch | Required | Required | Required nếu support |
| Mở shortcut/browser localhost | Required | Required | Required nếu support |
| Native Vault picker | Required | Required | Required nếu support |
| Keychain save/read/delete | Required | Required | Required nếu support |
| Đổi config + restart | Required | Required | Required nếu support |
| Chat SSE | Required | Required | Required nếu support |
| Citation/XLSX preview | Required | Required | Required nếu support |
| Sync/index read-only Vault | Required | Required | Required nếu support |
| Uninstall không xóa Vault | Required | Required | Required nếu support |
| Signed/notarized artifact | Required | Required | Required nếu support |

## 11. Rủi ro và kiểm soát

| Risk | Tác động | Kiểm soát | Owner |
|---|---|---|---|
| Static export không tương thích một phần Next app | Tăng scope runtime | Spike Phase 0; fallback standalone + bundled Node | FE/TechLead |
| Native dependency không được bundle | App không khởi động hoặc ingest lỗi | Build smoke test từng dependency trên OS matrix | BE/QA |
| Key lưu plaintext | Lộ credential | OS keychain bắt buộc; fail closed; artifact/log scan | BE |
| Config đổi nhưng container dùng config cũ | User tưởng đã áp dụng nhưng app sai | Restart/rebind có status và rollback | BE |
| Đổi Vault làm trộn index | Kết quả sai hoặc mất dữ liệu | Busy guard, provenance, không tự reindex thật | BE |
| Local API bị process khác gọi | Truy cập dữ liệu/cấu hình trái phép | Loopback only, session/auth boundary, rate limit | BE |
| Gatekeeper/Defender cảnh báo | User không cài được | Code signing, notarization, release artifact ổn định | TechLead |
| Installer xóa dữ liệu user | Mất Vault/index | Tách app data/Vault; uninstall test và explicit policy | QA |
| One-command script bị thay thế | Supply-chain risk | HTTPS, checksum, signature, không chạy script chưa xác minh | TechLead |
| Provider cost ngoài dự kiến | Tăng chi phí vận hành | Giữ daily budget, explicit test action, không gọi model lúc mở Settings | BE/FE |

## 12. Quyết định còn cần chốt trước public release

Không chặn implementation core:

1. Release host chính thức: GitHub Releases hay domain download riêng.
2. Có duy trì macOS Intel hay chỉ Apple Silicon.
3. Tên package/vendor/signing identity và tài khoản ký Windows/macOS.
4. Chính sách auto-update sau bản đầu.
5. Có hỗ trợ remote PWA sau packaged release hay không.

Nếu chưa có signing account, vẫn build và test internal unsigned artifact. Không gọi artifact đó là production-ready.

## 13. Không làm trong release đầu

- Không native rewrite bằng Swift/WinUI/Flutter/Tauri.
- Không Linux installer.
- Không tự động upload Vault.
- Không đóng gói API key, Vault hoặc index cá nhân.
- Không tự động reindex khi app khởi động nếu chưa có user action/policy.
- Không mở rebuild đang bị HOLD.
- Không thêm plugin system hoặc multi-user.
- Không lưu raw key để tiện backup.

## 14. Kết luận và release recommendation

**Recommendation: Proceed with conditions.**

Phương án ít rủi ro nhất là local web app cùng origin: FastAPI executable + frontend static + launcher/supervisor + OS keychain. Giữ nguyên business logic và API hiện tại, chỉ thêm lớp packaging, runtime configuration, Settings UI và lifecycle.

Chỉ phát hành public sau khi đạt đủ:

- máy sạch Windows/macOS chạy không cần Python/Node/Docker;
- Vault picker và read-only boundary đạt;
- ba role model/provider/key độc lập;
- không có raw key ngoài keychain và request lưu tạm thời;
- startup/restart/rollback không làm hỏng index/config;
- installer được ký; macOS được notarize;
- QA hoàn tất test matrix.

**Trạng thái hiện tại:** tài liệu và kiến trúc đã chốt; chưa có implementation packaging, installer hoặc release sign-off.
