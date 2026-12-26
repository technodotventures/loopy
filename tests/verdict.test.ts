import { expect, test } from "bun:test";
import workflow from "../.github/workflows/loopy-decide.yml";

// Execute the exact Actions snippets with a local PR and no GitHub client or credentials.
const { jobs } = workflow as { jobs: Record<string, { steps: { with?: { script?: string } }[] }> };
const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor;

function fixture() {
  const pr = {
    number: 17, state: "open", head: { sha: "candidate" }, base: { sha: "base" },
    labels: [{ name: "loopy:experiment" }, { name: "bug" }],
  };
  const messages: string[] = [];
  const pulls = {
    get: () => ({ data: pr }),
    update: ({ state }: { state: string }) => { pr.state = state; },
  };
  const issues = {
    removeLabel: ({ name }: { name: string }) => {
      pr.labels = pr.labels.filter(item => item.name !== name);
    },
    addLabels: ({ labels }: { labels: string[] }) => {
      pr.labels.push(...labels.map(name => ({ name })));
    },
    createComment: ({ body }: { body: string }) => { messages.push(body); },
  };

  async function run(job: "prepare" | "verdict", verdict?: string) {
    const source = jobs[job].steps.at(-1)?.with?.script;
    if (!source) throw new Error(`No github-script step in ${job}`);
    const action = new AsyncFunction("github", "context", "core", "require", "process", source);
    const decision = { verdict, gate_trace: [{ gate: "frozen", ok: false, detail: "~~~\n@viewer" }], decided_by: "test" };
    await action(
      { rest: { pulls, issues } },
      { repo: { owner: "local", repo: "test" }, issue: { number: pr.number } },
      { notice() {}, setFailed(message: string) { throw new Error(message); } },
      () => ({ readFileSync: () => JSON.stringify(decision) }),
      { env: { HEAD_SHA: "candidate", BASE_SHA: "base" } },
    );
  }
  return { pr, messages, run, issues, labels: () => pr.labels.map(label => label.name) };
}

test("a failed rescore cannot leave the previous verdict in place", async () => {
  const { pr, run, labels } = fixture();
  pr.labels.push({ name: "loopy:keep" }, { name: "loopy:needs-human" });
  await run("prepare");
  expect(labels()).toEqual(["loopy:experiment", "bug"]);
});

for (const verdict of ["keep", "needs-human", "revert"]) {
  test(`${verdict} labels the current revision and only revert closes it`, async () => {
    const { pr, run, labels, messages } = fixture();
    await run("verdict", verdict);
    expect(labels()).toEqual(["loopy:experiment", "bug", "loopy:" + verdict]);
    expect(pr.state).toBe(verdict === "revert" ? "closed" : "open");
    expect(messages).toHaveLength(1);
    expect(messages[0]).toContain("Commit candidate");
    expect(messages[0]).not.toContain("~~~\n@viewer");
  });
}

for (const part of ["head", "base", "state", "labels"] as const) {
  test(`changes to ${part} block verdicts and label removal`, async () => {
    const { pr, run, labels, messages } = fixture();
    if (part === "head" || part === "base") pr[part].sha = "changed";
    else if (part === "state") pr.state = "closed";
    else pr.labels.shift();
    pr.labels.push({ name: "loopy:keep" });
    const before = labels();
    await expect(run("prepare")).rejects.toThrow("revision changed");
    await run("verdict", "revert");
    expect(labels()).toEqual(before);
    expect(messages).toHaveLength(0);
  });
}

test("a push during the comment stops the label and close", async () => {
  const { pr, run, labels, issues } = fixture();
  issues.createComment = () => { pr.head.sha = "updated"; };
  await run("verdict", "revert");
  expect(labels()).toEqual(["loopy:experiment", "bug"]);
  expect(pr.state).toBe("open");
});

test("a push after labeling stops the close", async () => {
  const { pr, run, issues } = fixture();
  issues.addLabels = () => { pr.head.sha = "updated"; };
  await run("verdict", "revert");
  expect(pr.state).toBe("open");
});
