// Loaded by actions/github-script from the trusted base checkout.
type Repo = { owner: string; repo: string };
type Pull = Repo & { pull_number: number };
type Issue = Repo & { issue_number: number };
type Revision = {
  number: number;
  state: string;
  head: { sha: string; ref: string };
  base: { sha: string; ref: string };
  labels: { name: string }[];
};
type Context = { repo: Repo; payload: { pull_request: Revision } };
type Client = {
  pulls: {
    get(pull: Pull): Promise<{ data: Revision }>;
    update(pull: Pull & { state: "closed" }): Promise<unknown>;
  };
  issues: {
    removeLabel(issue: Issue & { name: string }): Promise<unknown>;
    addLabels(issue: Issue & { labels: string[] }): Promise<unknown>;
    createComment(issue: Issue & { body: string }): Promise<unknown>;
  };
};
type Decision = {
  verdict: string;
  gate_trace: { gate: string; ok: boolean; detail?: string }[];
  decided_by: string;
};

const verdicts = ["keep", "revert", "needs-human"];

export function experiment({ pulls, issues }: Client, { repo, payload }: Context) {
  const expected = payload.pull_request;
  const pull = { ...repo, pull_number: expected.number };
  const issue = { ...repo, issue_number: expected.number };

  async function currentLabels() {
    const { data: pr } = await pulls.get(pull);
    if (pr.state !== "open" || pr.head.sha !== expected.head.sha || pr.base.sha !== expected.base.sha ||
        pr.head.ref !== expected.head.ref || pr.base.ref !== expected.base.ref) return;
    const labels = new Set(pr.labels.map(label => label.name));
    if (labels.has("loopy:experiment")) return labels;
  }

  async function retirePrevious() {
    let labels = await currentLabels();
    for (const verdict of verdicts) {
      const name = "loopy:" + verdict;
      if (!labels?.has(name)) continue;
      await issues.removeLabel({ ...issue, name });
      labels = await currentLabels();
    }
    return labels;
  }

  return {
    async prepare() {
      if (!await retirePrevious()) throw new Error("Experiment revision changed before scoring");
    },

    async publish({ verdict, gate_trace, decided_by }: Decision) {
      if (!verdicts.includes(verdict)) throw new Error("Invalid verdict");
      const rows = gate_trace.map(({ gate, ok, detail }) =>
        [gate, ok ? "pass" : "fail", detail].join(" | ").replaceAll("~", "∼").replace(/[\r\n]/g, " ").slice(0, 4000));
      const body = [
        "### Loopy decide · " + verdict,
        "Commit " + expected.head.sha,
        "",
        "~~~text",
        ...rows,
        "~~~",
        decided_by,
      ].join("\n");
      if (!await currentLabels()) return;
      await issues.createComment({ ...issue, body });
      if (!await retirePrevious()) return;
      await issues.addLabels({ ...issue, labels: ["loopy:" + verdict] });
      if (verdict === "revert" && (await currentLabels())?.has("loopy:revert")) {
        await pulls.update({ ...pull, state: "closed" });
      }
    },
  };
}
