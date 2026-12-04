import re

from lib.types import (AccessRequest, Classification, Decision, GatewayConnection,
                       PiiSpan, PiiType, Principal)
from lib.vn_codes import PROVINCE_CODES

# Mẫu email cấp sẵn. Mẫu điện thoại và CCCD viết theo bảng trong docs/POLICY.md.
_EMAIL = r"[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,63}"

# Điện thoại: 0 hoặc +84, rồi đúng 9 chữ số (chữ số đầu 3/5/7/8/9); giữa các ký tự cho phép tối đa một dấu cách, "." hoặc "-".
_PHONE = r"(?:\+84|0)[ .\-]?[35789](?:[ .\-]?[0-9]){8}"
# CCCD: đúng 12 chữ số liền nhau; ba chữ số đầu phải là mã tỉnh hợp lệ (kiểm riêng bằng PROVINCE_CODES).
_NATIONAL_ID = r"[0-9]{12}"

# Câu lệnh cố định của PEP. Tham số duy nhất là vùng lấy từ Decision.
_QUERY = ("SELECT order_id, region, order_status, amount_vnd, masked_email, delivery_note "
          "FROM serving.orders_agent WHERE region = ? ORDER BY order_id")



def _standalone(text: str, start: int, end: int, pii_type: str) -> bool:
    """Match chỉ hợp lệ khi đứng độc lập, không nằm giữa mã nghiệp vụ hay số dài hơn."""
    before_bad = "_." + ("@" if pii_type == "EMAIL" else "") + ("+-" if pii_type == "PHONE" else "") \
        + ("-" if pii_type == "NATIONAL_ID" else "")
    after_bad = "_" + ("@-" if pii_type == "EMAIL" else "")
    if start > 0:
        char = text[start - 1]
        if char.isalnum() or char in before_bad:
            return False
    if end < len(text):
        char = text[end]
        if char.isalnum() or char in after_bad:
            return False
        # Điện thoại và CCCD không được nối tiếp bằng dấu phân cách rồi chữ số.
        if pii_type != "EMAIL" and char in " .-" and end + 1 < len(text) and text[end + 1].isdigit():
            return False
    return True


def detect_pii(value: str | None) -> PiiType | None:
    """Nhận một giá trị chuỗi hoặc None.
    Trả EMAIL, PHONE, NATIONAL_ID khi toàn giá trị khớp, ngược lại trả None.
    Giá trị trống và mã đơn lẫn trong chuỗi được loại. Xét mã tỉnh cho CCCD.
    Số di động có 9 chữ số sau +84 có thể khớp PHONE, còn hotline 1900 6868 thì không.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if re.fullmatch(_EMAIL, text):
        return "EMAIL"
    if re.fullmatch(_PHONE, text):
        return "PHONE"
    # Toàn giá trị phải là 12 chữ số, nên mã đơn lẫn trong chuỗi không bị nhận nhầm.
    if re.fullmatch(_NATIONAL_ID, text) and text[:3] in PROVINCE_CODES:
        return "NATIONAL_ID"
    return None


def find_pii_spans(text: str) -> list[PiiSpan]:
    """Nhận văn bản tự do, ví dụ ghi chú giao hàng.
    Trả danh sách PiiSpan theo thứ tự vị trí, offset đầu bao gồm và cuối loại trừ.
    Văn bản rỗng cho danh sách rỗng. Bỏ match nằm giữa mã nghiệp vụ và tránh span chồng lấp.
    Chuỗi `Mã 240000` có 0 span. Chuỗi chứa một email độc lập có 1 span.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not text:
        return []
    candidates: list[PiiSpan] = []
    for pii_type, pattern in (("EMAIL", _EMAIL), ("PHONE", _PHONE), ("NATIONAL_ID", _NATIONAL_ID)):
        for match in re.finditer(pattern, text):
            start, end = match.span()
            if pii_type == "NATIONAL_ID" and text[start:start + 3] not in PROVINCE_CODES:
                continue
            if _standalone(text, start, end, pii_type):
                candidates.append(PiiSpan(start, end, pii_type))
    # Sắp theo vị trí (dài trước khi cùng điểm đầu) rồi bỏ span chồng lấp.
    candidates.sort(key=lambda span: (span.start, -(span.end - span.start)))
    spans: list[PiiSpan] = []
    for span in candidates:
        if not spans or span.start >= spans[-1].end:
            spans.append(span)
    return spans


def classify_columns(samples: dict[str, list[str | None]],
                     threshold: float = 0.8) -> dict[str, Classification]:
    """Nhận ánh xạ tên cột sang danh sách mẫu và ngưỡng từ 0 đến 1.
    Trả ánh xạ tên cột sang nhãn Classification.
    Bỏ mẫu trống. Cột là restricted khi tỉ lệ giá trị detect_pii nhận ra đạt ngưỡng,
    ngược lại là internal. Khi không có mẫu sử dụng được, mặc định restricted.
    4/5 giá trị khớp ở ngưỡng 0,8 cho nhãn restricted.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    labels: dict[str, Classification] = {}
    for column, values in samples.items():
        usable = [v for v in values if isinstance(v, str) and v.strip()]
        if not usable:
            # Không có mẫu để đo thì giữ mức thận trọng nhất.
            labels[column] = "restricted"
            continue
        hits = sum(detect_pii(v) is not None for v in usable)
        labels[column] = "restricted" if hits >= threshold * len(usable) else "internal"
    return labels


def decide(principal: Principal | None, request: AccessRequest) -> Decision:
    """Nhận principal từ registry hoặc None và một AccessRequest.
    Trả Decision gồm allow, mã nguyên nhân và vùng tin cậy khi cho phép.
    Thiếu principal, sai danh tính hoặc thiếu vùng bị từ chối. Xét đúng thứ tự lý do.
    Ma trận 8 request fixture có 2 allow và 6 deny, trong đó agent NORTH yêu cầu SOUTH bị từ chối.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    # Thứ tự lý do: UNKNOWN_PRINCIPAL, ROLE_DENIED, ACTION_DENIED, RESOURCE_DENIED, REGION_DENIED.
    if principal is None or principal.principal_id != request.principal_id:
        return Decision(False, "UNKNOWN_PRINCIPAL")
    if principal.role != "agent":
        return Decision(False, "ROLE_DENIED")
    if request.action != "read":
        return Decision(False, "ACTION_DENIED")
    if request.resource != "orders_agent":
        return Decision(False, "RESOURCE_DENIED")
    # Vùng lấy từ registry; vùng tự khai trong request phải trùng, thiếu vùng thì từ chối.
    if not principal.region or request.region != principal.region:
        return Decision(False, "REGION_DENIED")
    return Decision(True, "ALLOW_REGION", principal.region)


def read_orders(con: GatewayConnection, decision: Decision) -> list[dict]:
    """Nhận kết nối gateway và Decision từ PDP.
    Trả hàng của view agent dưới dạng danh sách dict.
    Deny hoặc không có vùng trả danh sách rỗng và không thực thi SQL.
    Khi cho phép: con.execute(_QUERY, [vùng]) trả cursor; cursor.description cho tên cột
    và cursor.fetchall() cho các hàng.
    Trong fixture, một allow NORTH trả 1 hàng 240.000 VND, một deny thực hiện 0 truy vấn.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not decision.allow or not decision.region:
        return []
    cursor = con.execute(_QUERY, [decision.region])
    columns = [item[0] for item in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]
