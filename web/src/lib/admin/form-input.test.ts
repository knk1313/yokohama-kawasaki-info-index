import { beforeEach, describe, expect, it, vi } from "vitest";

const calls = vi.hoisted(() => ({ rpc: [] as [string, unknown][], flash: [] as unknown[][], failing: null as string | null }));

const before = {
  name: "見本の催し",
  summary: "元の概要",
  occurrences: [{ starts_on: "2027-01-10", ends_on: "2027-01-10", start_time: null, end_time: null, days_known: true }],
};

vi.mock("server-only", () => ({}));
vi.mock("next/cache", () => ({ revalidatePath: () => undefined, updateTag: () => undefined }));
vi.mock("next/headers", () => ({ headers: async () => new Headers() }));
vi.mock("next/navigation", () => ({
  redirect: (path: string) => {
    throw new Error(`redirect ${path}`);
  },
}));
vi.mock("./flash", () => ({ flash: async (...notice: unknown[]) => void calls.flash.push(notice) }));
vi.mock("./session", () => ({ LOGIN_PATH: "/admin/login", isAdminClaims: () => true, requireAdmin: async () => undefined }));
vi.mock("./server-client", () => ({
  adminClient: async () => ({
    rpc: async (name: string, args: unknown) => {
      calls.rpc.push([name, args]);
      if (name === "admin_snapshot") return { data: before, error: null };
      return { data: "0123456789", error: calls.failing === name ? { message: "壊れています" } : null };
    },
  }),
}));

const { createEntityForm, updateEntityForm } = await import("./actions");
const { NOTHING_SENT } = await import("./notice");

function sent(values: Record<string, string>): FormData {
  const form = new FormData();
  for (const [name, value] of Object.entries({ kind: "event", entity_id: "e1", return_to: "/admin/review/r1", ...values })) form.set(name, value);
  return form;
}

const written = () => calls.rpc.map(([name]) => name).filter((name) => name !== "admin_snapshot");

describe("what the admin typed into the form of a record", () => {
  beforeEach(() => {
    Object.assign(calls, { rpc: [], flash: [], failing: null });
  });

  it("comes back with the reasons when one line cannot be read, and nothing is saved, so that one slip does not cost the other fields", async () => {
    const state = await updateEntityForm(NOTHING_SENT, sent({ name: "見本の催し", summary: "書き直した概要", occurrences: "2027/1/17" }));
    expect(state.errors).toEqual(["1行目「2027/1/17」を日付として読めません"]);
    expect(state.values).toMatchObject({ summary: "書き直した概要", occurrences: "2027/1/17" });
    expect(written()).toEqual([]);
  });

  it("stays on the form even when the admin came from a review, since the page to go back to has no form to mend", async () => {
    await expect(updateEntityForm(NOTHING_SENT, sent({ name: "見本の催し", occurrences: "2027/1/17" }))).resolves.toBeDefined();
    expect(calls.flash).toEqual([]);
  });

  it("comes back too when the database refuses the change or the new record", async () => {
    calls.failing = "admin_update_entity";
    const changed = await updateEntityForm(NOTHING_SENT, sent({ name: "見本の催し", summary: "書き直した概要" }));
    expect(changed).toMatchObject({ message: "保存できませんでした：壊れています。", values: { summary: "書き直した概要" } });
    calls.failing = "admin_create_entity";
    const created = await createEntityForm(NOTHING_SENT, sent({ name: "新しい催し", summary: "新しい概要" }));
    expect(created).toMatchObject({ message: "登録できませんでした：壊れています。", values: { name: "新しい催し", summary: "新しい概要" } });
  });

  it("is counted anew each time, since the fields are drawn again only when the count changes", async () => {
    const first = await createEntityForm(NOTHING_SENT, sent({ name: "" }));
    const second = await createEntityForm(first, sent({ name: " " }));
    expect([NOTHING_SENT.times, first.times, second.times]).toEqual([0, 1, 2]);
  });

  it("leaves out what Next.js and React put into the form for themselves", async () => {
    const state = await createEntityForm(NOTHING_SENT, sent({ name: "", $ACTION_KEY: "k" }));
    expect(Object.keys(state.values)).not.toContain("$ACTION_KEY");
  });

  it("goes back to where the admin came from with a notice once it is saved", async () => {
    await expect(updateEntityForm(NOTHING_SENT, sent({ name: "見本の催し", summary: "書き直した概要", occurrences: "2027-01-10" }))).rejects.toThrow("redirect /admin/review/r1");
    expect(calls.flash).toEqual([["success", "1項目を保存しました。", []]]);
  });
});
