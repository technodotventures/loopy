import { expect, test } from "bun:test";
import { experiment } from "../tools/gh_verdict.mts";

function fixture() {
  const pr = {
    number: 17, state: "open", head: { sha: "candidate", ref: "loopy/prop-17" }, base: { sha: "base", ref: "main" },
    labels: [{ name: "loopy:experiment" }, { name: "bug" }],
  };
  const messages: string[] = [];
  const pulls = {
    get: async () => ({ data: structuredClone(pr) }),
    update: async ({ state }: { state: string }) => { pr.state = state; },
  };
  const issues = {
    removeLabel: async ({ name }: { name: string }) => {
      pr.labels = pr.labels.filter(item => item.name.toLowerCase() !== name.toLowerCase());
    },
    addLabels: async ({ labels }: { labels: string[] }) => {
      pr.labels.push(...labels.map(name => ({ name })));
    },
    createComment: async ({ body }: { body: string }) => { messages.push(body); },
  };

  const subject = experiment({ pulls, issues }, {
    repo: { owner: "local", repo: "test" },
    payload: { pull_request: structuredClone(pr) },
  });
  function publish(verdict: string) {
    return subject.publish({
      verdict,
      gate_trace: [{ gate: "frozen", ok: false, detail: "~~~\n@viewer" }],
      decided_by: "test",
    });
  }
  return { pr, messages, prepare: subject.prepare, publish, issues, labels: () => pr.labels.map(label => label.name) };
}

test("a failed rescore cannot leave the previous verdict in place", async () => {
  const { pr, prepare, labels } = fixture();
  pr.labels.push({ name: "loopy:keep" }, { name: "loopy:needs-human" });
  await prepare();
  expect(labels()).toEqual(["loopy:experiment", "bug"]);
});

test("label matching follows GitHub's case-insensitive workflow conditions", async () => {
  const { pr, prepare, labels } = fixture();
  pr.labels = [{ name: "Loopy:Experiment" }, { name: "Loopy:Keep" }];
  await prepare();
  expect(labels()).toEqual(["Loopy:Experiment"]);
});

for (const verdict of ["keep", "needs-human", "revert"]) {
  test(`${verdict} labels the current revision and only revert closes it`, async () => {
    const { pr, publish, labels, messages } = fixture();
    await publish(verdict);
    expect(labels()).toEqual(["loopy:experiment", "bug", "loopy:" + verdict]);
    expect(pr.state).toBe(verdict === "revert" ? "closed" : "open");
    expect(messages).toHaveLength(1);
    expect(messages[0]).toContain("Commit candidate");
    expect(messages[0]).not.toContain("~~~\n@viewer");
  });
}

for (const part of ["head", "base", "state", "labels"] as const) {
  test(`changes to ${part} block verdicts and label removal`, async () => {
    const { pr, prepare, publish, labels, messages } = fixture();
    if (part === "head" || part === "base") pr[part].sha = "changed";
    else if (part === "state") pr.state = "closed";
    else pr.labels.shift();
    pr.labels.push({ name: "loopy:keep" });
    const before = labels();
    await expect(prepare()).rejects.toThrow("revision changed");
    await publish("revert");
    expect(labels()).toEqual(before);
    expect(messages).toHaveLength(0);
  });
}

test("a push during the comment stops the label and close", async () => {
  const { pr, publish, labels, issues } = fixture();
  issues.createComment = async () => { pr.head.sha = "updated"; };
  await publish("revert");
  expect(labels()).toEqual(["loopy:experiment", "bug"]);
  expect(pr.state).toBe("open");
});

test("a push after labeling stops the close", async () => {
  const { pr, publish, issues } = fixture();
  issues.addLabels = async () => { pr.head.sha = "updated"; };
  await publish("revert");
  expect(pr.state).toBe("open");
});

test("a conflicting verdict added concurrently prevents closing the PR", async () => {
  const { pr, publish, issues } = fixture();
  issues.addLabels = async () => {
    pr.labels.push({ name: "loopy:revert" }, { name: "loopy:needs-human" });
  };
  await publish("revert");
  expect(pr.state).toBe("open");
});

test("publishing replaces verdicts added during scoring", async () => {
  const { pr, prepare, publish, labels } = fixture();
  await prepare();
  pr.labels.push({ name: "loopy:keep" });
  await publish("needs-human");
  expect(labels()).toEqual(["loopy:experiment", "bug", "loopy:needs-human"]);
});

test("retargeting to a branch at the same commit prevents writes", async () => {
  const { pr, publish, messages } = fixture();
  pr.base.ref = "other";
  await publish("keep");
  expect(messages).toHaveLength(0);
});

test("invalid decisions never mutate the pull request", async () => {
  const { publish, messages, labels } = fixture();
  await expect(publish("close")).rejects.toThrow("Invalid verdict");
  expect(messages).toHaveLength(0);
  expect(labels()).toEqual(["loopy:experiment", "bug"]);
});

test("a push during label removal stops further changes", async () => {
  const { pr, prepare, issues } = fixture();
  pr.labels.push({ name: "loopy:keep" }, { name: "loopy:needs-human" });
  let removed = 0;
  issues.removeLabel = async () => {
    removed++;
    pr.head.sha = "new";
  };
  await expect(prepare()).rejects.toThrow("revision changed");
  expect(removed).toBe(1);
});
