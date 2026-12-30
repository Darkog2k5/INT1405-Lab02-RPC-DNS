# INT1405 — Bài tập Chương 02: Communication & Naming Lab (RPC / DNS)

## Thông tin chung (Nhóm A)
- **Trường:** Khoa Công nghệ Thông tin 2, Học viện Công nghệ Bưu chính Viễn thông - Phân viện Thành phố Hồ Chí Minh
- **Môn học phần:** INT1405 — Hệ thống Phân tán (Distributed Systems)
- **Họ và tên sinh viên:** Phạm Tuấn Kiệt
- **Mã sinh viên:** N23DCCN034
- **Email trường cung cấp:** n23dccn034@student.ptithcm.edu.vn
- **Lưu ý tài khoản Git:** Repo được tạo bằng email cá nhân; mọi liên lạc học vụ sử dụng email trường nêu trên theo đúng quy định.

---

## Mô tả bài tập (Nhóm B)

- **Chương học:** Chương 02 — Communication & Naming (*Group 1 — Attendance Labs*)
- **Đề bài chính thức:** *Communication & Naming Lab (RPC / DNS)* — Cấu hình và cài đặt RPC client–server stub cơ bản trên TCP Socket, kết hợp bộ phân giải tên miền phân cấp DNS (*hierarchical zone & record resolution*).

### Các yêu cầu kỹ thuật được triển khai
1. **Communication Protocol Correctness (40%):**
   - Giao thức **JSON-RPC 2.0** tự viết trên TCP Socket (`rpc_protocol.py`) sử dụng **4-byte big-endian length-prefixed framing** để tránh phân mảnh gói tin TCP.
   - Đầy đủ cơ chế **marshalling / unmarshalling**, mã lỗi chuẩn (`-32700` Parse Error, `-32600` Invalid Request, `-32601` Method Not Found, `-32602` Invalid Params, `-32603` Internal Error) và xử lý **timeout** phía Client.
   - Tách rõ **RPC Client Stub** (`rpc_client.py`) và **RPC Server Stub** (`rpc_server.py`) đa luồng.
2. **Naming Resolution Behavior (40%):**
   - Hệ thống **DNS Hierarchical Resolver** (`dns_resolver.py`) đọc cấu hình từ 3 file zone phân cấp (`zones/root.json` → `zones/tld_vn.json` → `zones/auth_ptithcm.json`).
   - Hỗ trợ các bản ghi `NS`, `A`, `CNAME` (tự động bám chuỗi alias kèm chống vòng lặp), `MX`, `SRV` và mã trạng thái `NOERROR`, `NXDOMAIN`, `NODATA`.
   - Hỗ trợ cả 2 chế độ truy vấn **Iterative** và **Recursive**, xuất **query trace logs** chi tiết từng bước chuyển tiếp.
   - Tích hợp thực tế: **RPC Client Stub** dùng DNS phân giải tên miền dịch vụ (ví dụ `api.ptithcm.edu.vn` → `CNAME` → `rpc.service.ptithcm.edu.vn` → `127.0.0.1`) trước khi thiết lập kết nối TCP RPC.
3. **Test Documentation & Verification (20%):**
   - Kịch bản demo tự động (`run_demo.py`) xuất log ra console và lưu vào `logs/dns_trace.log`, `logs/rpc_trace.log`.
   - Bộ unit test (`test_lab02.py`) kiểm chứng 9 test case phủ toàn bộ tính năng DNS và RPC.

---

## Cấu trúc thư mục & Kiến trúc hệ thống

```text
INT1405-Lab02-RPC-DNS/
├── zones/
│   ├── root.json               # Root Zone (.) ủy quyền TLD .vn
│   ├── tld_vn.json             # TLD Zone (.vn) ủy quyền ptithcm.edu.vn
│   └── auth_ptithcm.json       # Authoritative Zone chứa A, CNAME, MX, NS, SRV
├── logs/
│   ├── dns_trace.log           # Log truy vấn DNS phân cấp
│   └── rpc_trace.log           # Log giao tiếp RPC Client-Server
├── screenshots/
│   ├── 01_dns_resolution_trace.png
│   └── 02_rpc_client_server.png
├── dns_resolver.py             # Bộ phân giải DNS (Iterative & Recursive) + CLI
├── rpc_protocol.py             # JSON-RPC framing, marshalling/unmarshalling, error codes
├── rpc_server.py               # RPC Server Stub đa luồng trên TCP Socket
├── rpc_client.py               # RPC Client Stub tích hợp DNS Resolver
├── run_demo.py                 # Kịch bản demo tự động (DNS + RPC)
├── test_lab02.py               # Bộ kiểm thử đơn vị (unittest)
└── README.md
```

### Sơ đồ luồng phân giải DNS & gọi thủ tục từ xa (RPC)

```mermaid
sequenceDiagram
    participant C as RPC Client Stub
    participant R as DNS Resolver
    participant Root as Root NS (.)
    participant TLD as TLD NS (.vn)
    participant Auth as Auth NS (ptithcm.edu.vn)
    participant S as RPC Server Stub (127.0.0.1:9000)

    C->>R: Resolve api.ptithcm.edu.vn (A)
    R->>Root: Query api.ptithcm.edu.vn
    Root-->>R: Referral -> ns1.vn.
    R->>TLD: Query api.ptithcm.edu.vn
    TLD-->>R: Referral -> ns1.ptithcm.edu.vn.
    R->>Auth: Query api.ptithcm.edu.vn
    Auth-->>R: CNAME -> rpc.service.ptithcm.edu.vn.
    R->>Auth: Resolve rpc.service.ptithcm.edu.vn. (A)
    Auth-->>R: Answer: 127.0.0.1 (TTL 300)
    R-->>C: 127.0.0.1

    C->>S: TCP Connect (127.0.0.1:9000) + JSON-RPC Request
    S-->>C: JSON-RPC Response (result / error)
```

---

## Hướng dẫn cài đặt & Kịch bản Demo thủ công

### Yêu cầu môi trường
- **Python 3.8+** (chỉ sử dụng thư viện chuẩn, **không cần `pip install`**).

### 1. Chạy nhanh toàn bộ demo tự động & unit test

```powershell
# Chạy toàn bộ 9 unit tests
python test_lab02.py

# Chạy kịch bản demo đầy đủ (Phần 1: DNS + Phần 2: RPC)
python run_demo.py
```

### 2. Kịch bản demo thủ công từng bước

#### Bước 1 — Kiểm thử phân giải DNS phân cấp (CLI)
Mở terminal tại thư mục dự án và chạy lần lượt các lệnh sau:

```powershell
# 1) Phân giải bản ghi A theo chế độ Iterative (Root -> TLD -> Authoritative)
python dns_resolver.py rpc.service.ptithcm.edu.vn --type A --mode iterative

# 2) Phân giải bí danh CNAME theo chế độ Recursive (api -> rpc.service -> 127.0.0.1)
python dns_resolver.py api.ptithcm.edu.vn --type A --mode recursive

# 3) Phân giải bản ghi MX (Mail Exchange)
python dns_resolver.py ptithcm.edu.vn --type MX --mode iterative

# 4) Kiểm thử tên miền không tồn tại (NXDOMAIN)
python dns_resolver.py unknown.ptithcm.edu.vn --type A --mode iterative
```

**Kết quả kỳ vọng:**
- Lệnh 1 trả về `Status: NOERROR`, đáp án `127.0.0.1` sau 3 bước `REFERRAL` → `ANSWER`.
- Lệnh 2 bám theo chuỗi `CNAME` (`api.ptithcm.edu.vn.` → `rpc.service.ptithcm.edu.vn.`) và trả về `127.0.0.1`.
- Lệnh 3 trả về `10 mail.ptithcm.edu.vn.`.
- Lệnh 4 trả về `Status: NXDOMAIN` với `Answers: (none)`.

#### Bước 2 — Chạy tách biệt RPC Server và RPC Client trên 2 terminal

- **Terminal 1 (Khởi động RPC Server):**
  ```powershell
  python rpc_server.py --host 127.0.0.1 --port 9000
  ```
  Server sẽ lắng nghe tại `127.0.0.1:9000` và hiển thị danh sách các thủ tục đã đăng ký (`add`, `divide`, `echo`, `get_student_info`, `slow_task`).

- **Terminal 2 (Chạy RPC Client phân giải DNS rồi gọi RPC):**
  ```powershell
  python rpc_client.py --host api.ptithcm.edu.vn --port 9000 --mode iterative
  ```
  Client sẽ phân giải `api.ptithcm.edu.vn` qua DNS ra `127.0.0.1:9000`, gọi các thủ tục từ xa và in kết quả; đồng thời Terminal 1 ghi nhận đầy đủ log `id`, `method`, `params`, trạng thái `OK` và thời gian xử lý.

#### Bước 3 — Kiểm thử các tình huống lỗi & timeout của RPC
Chạy phần demo RPC tích hợp để quan sát đầy đủ cả gọi thành công lẫn bắt lỗi (`INVALID_PARAMS`, `METHOD_NOT_FOUND`, `TimeoutError`):

```powershell
python run_demo.py --part rpc
```

---

## Ảnh chụp màn hình minh chứng

### 1. Trace phân giải DNS phân cấp (Root → TLD → Authoritative)
![DNS Hierarchical Resolution Trace](screenshots/01_dns_resolution_trace.png)

### 2. Giao tiếp RPC Client–Server qua địa chỉ phân giải từ DNS
![RPC Client Server Trace](screenshots/02_rpc_client_server.png)
