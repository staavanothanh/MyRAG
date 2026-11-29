import test from "node:test";
import assert from "node:assert/strict";
import { getVerificationDisplay } from "../src/lib/verification.ts";

test("verified with full coverage renders green verified label", () => {
  const res = getVerificationDisplay({
    status: "verified",
    risk: 0.05,
    coverage: {
      checked: 4,
      total: 4,
      answer_checked_chars: 1200,
      answer_total_chars: 1200,
    },
  });
  assert.equal(res.kind, "verified");
  assert.equal(res.label, "Đã đối chiếu nguồn");
});

test("legacy verified payload missing coverage never renders green verified", () => {
  const res = getVerificationDisplay({
    status: "verified",
    risk: 0.05,
    reason: "Legacy message",
  });
  assert.notEqual(res.kind, "verified");
  assert.equal(res.kind, "legacy_unverified_coverage");
  assert.equal(res.label, "Mới đối chiếu một phần");
});

test("caution with partial citation or answer coverage renders partial label", () => {
  const resCits = getVerificationDisplay({
    status: "caution",
    risk: 0.08,
    code_check: { cited_count: 2, matched_count: 2, unmatched_labels: [] },
    coverage: {
      checked: 16,
      total: 22,
      answer_checked_chars: 900,
      answer_total_chars: 900,
    },
  });
  assert.equal(resCits.kind, "partial");
  assert.equal(resCits.label, "Mới đối chiếu một phần");

  const resChars = getVerificationDisplay({
    status: "caution",
    risk: 0.1,
    code_check: { cited_count: 1, matched_count: 1, unmatched_labels: [] },
    coverage: {
      checked: 2,
      total: 2,
      answer_checked_chars: 4000,
      answer_total_chars: 4600,
    },
  });
  assert.equal(resChars.kind, "partial");
  assert.equal(resChars.label, "Mới đối chiếu một phần");
});

test("caution with unmatched citation or high risk renders caution label", () => {
  const res = getVerificationDisplay({
    status: "caution",
    risk: 0.85,
    code_check: {
      cited_count: 1,
      matched_count: 0,
      unmatched_labels: ["fake.pdf | Trang 99"],
    },
    coverage: {
      checked: 1,
      total: 1,
      answer_checked_chars: 200,
      answer_total_chars: 200,
    },
  });
  assert.equal(res.kind, "caution");
  assert.equal(res.label, "Cần xem lại nguồn");
});
