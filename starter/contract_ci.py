from typing import Literal

from lib.contracts import (contract_columns, contract_primary_key, enum, fixture_valid, logical_type,
                           migration_matches, valid_contract, version)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership


def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    Đổi tên được biểu diễn bằng hai thay đổi. Xét cả enum, khóa chính và mô tả.
    Đổi status thành order_status từ 1.4.0 lên 1.5.0 tạo 2 thay đổi phá tương thích.
    kind thuộc REMOVE, ADD, TYPE, REQUIRED, ENUM, DESCRIPTION, CLASSIFICATION, PRIMARY_KEY.
    classification là BREAKING hoặc COMPATIBLE theo docs/CONTRACT_RULES.md.
    Phần cột mất và cột thêm đã cấp sẵn. Cần bổ sung cột chung và khóa chính.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes = []
    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))
    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))
    for field in sorted(old.keys() & new.keys()):
        before, after = old[field], new[field]
        # Kiểu: chỉ int -> bigint là mở rộng an toàn; mọi đổi kiểu khác đều phá tương thích.
        before_type, after_type = logical_type(before), logical_type(after)
        if before_type != after_type:
            widening = (before_type, after_type) == ("int", "bigint")
            changes.append(Change(field, "TYPE", "COMPATIBLE" if widening else "BREAKING",
                                  before_type, after_type))
        # Bắt buộc: optional -> required phá tương thích; required -> optional thì không.
        was_required, is_required = bool(before.get("required")), bool(after.get("required"))
        if was_required != is_required:
            changes.append(Change(field, "REQUIRED", "BREAKING" if is_required else "COMPATIBLE",
                                  was_required, is_required))
        # Miền enum: thêm giá trị là mở rộng; bớt giá trị hoặc thêm ràng buộc mới là thu hẹp.
        before_enum, after_enum = enum(before), enum(after)
        if before_enum != after_enum:
            if before_enum is None:
                broken = True
            elif after_enum is None:
                broken = False
            else:
                broken = not set(before_enum) <= set(after_enum)
            changes.append(Change(field, "ENUM", "BREAKING" if broken else "COMPATIBLE",
                                  before_enum, after_enum))
        if before.get("description") != after.get("description"):
            changes.append(Change(field, "DESCRIPTION", "COMPATIBLE",
                                  before.get("description"), after.get("description")))
        if before.get("classification") != after.get("classification"):
            changes.append(Change(field, "CLASSIFICATION", "COMPATIBLE",
                                  before.get("classification"), after.get("classification")))
    old_key, new_key = contract_primary_key(base), contract_primary_key(proposed)
    if old_key != new_key:
        changes.append(Change("primaryKey", "PRIMARY_KEY", "BREAKING", old_key, new_key))
    return changes


def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    Danh sách rỗng có mức tối thiểu patch.
    Thêm 1 cột optional và sửa 1 mô tả yêu cầu minor, ví dụ 1.4.0 lên 1.5.0.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if any(item.classification == "BREAKING" for item in changes):
        return "major"
    # Chỉ sửa mô tả (hoặc không đổi gì) thì patch; mọi thay đổi tương thích khác cần minor.
    if any(item.kind != "DESCRIPTION" for item in changes):
        return "minor"
    return "patch"


def contract_gate(base: Contract, proposed: Contract, migration: Migration | None,
                  trusted_approvals: list[Approval], ownership: Ownership,
                  rows: list[dict[str, object]]) -> CiResult:
    """Nhận base, candidate, migration tùy chọn, registry phê duyệt tin cậy, ownership và các hàng fixture.
    Trả CiResult(decision, reason, fixture_check, changes). decision là PASS hoặc BLOCK.
    reason theo bảng "Thứ tự quyết định" trong docs/CONTRACT_RULES.md. Hai reason khi PASS là
    COMPATIBLE_CHANGE (không tăng major) và MIGRATION_VERIFIED (tăng major).
    fixture_check là SKIPPED khi chưa chạy fixture, PASS hoặc FAIL khi đã chạy.
    version(contract) trả bộ số (major, minor, patch). migration_matches và fixture_valid
    được cấp sẵn trong lib/contracts.py.
    Kiểm hình dạng và phiên bản trước khi kiểm phê duyệt, migration và fixture. Fixture rỗng không xác nhận migration.
    Đổi cột ở 1.5.0 bị BLOCK. Candidate 2.0.0 cần đủ phê duyệt khớp digest và fixture đạt.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if (not valid_contract(base) or not valid_contract(proposed)
            or base.document["id"] != proposed.document["id"]):
        return CiResult("BLOCK", "INVALID_CONTRACT")
    changes = classify_changes(base, proposed)
    needed = required_bump(changes)
    old_v, new_v = version(base), version(proposed)
    major_raised = new_v[0] > old_v[0]
    # 1. Breaking mà chưa tăng major.
    if needed == "major" and not major_raised:
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", "SKIPPED", changes)
    # 2. Phiên bản phải tăng đủ mức còn lại (candidate trùng base cũng bị chặn ở đây).
    enough = {
        "major": major_raised,
        "minor": major_raised or (new_v[0] == old_v[0] and new_v[1] > old_v[1]),
        "patch": new_v > old_v,
    }[needed]
    if not enough:
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", "SKIPPED", changes)
    if major_raised:
        # 3. Phê duyệt từ registry tin cậy phải đúng phiên bản và đúng digest của tệp candidate.
        approved = {item.consumer_id for item in trusted_approvals
                    if item.to_version == proposed.document["version"]
                    and item.candidate_sha256 == proposed.sha256}
        if not ownership.required_consumers <= approved:
            return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", "SKIPPED", changes)
        # 4. Migration phải khớp phiên bản và alias.
        if not migration_matches(base, proposed, migration):
            return CiResult("BLOCK", "MIGRATION_MISMATCH", "SKIPPED", changes)
    # 5. Fixture (migration chỉ truyền khi major). Fixture rỗng không xác nhận được gì.
    if not fixture_valid(proposed, rows, migration if major_raised else None):
        return CiResult("BLOCK", "FIXTURE_FAILED", "FAIL", changes)
    reason = "MIGRATION_VERIFIED" if major_raised else "COMPATIBLE_CHANGE"
    return CiResult("PASS", reason, "PASS", changes)
