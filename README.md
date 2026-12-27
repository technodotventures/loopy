<p align="center">
  <a href="https://loopy.systems/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="brand/loopy-wordmark-dark.svg">
      <img src="brand/loopy-wordmark-light.svg" alt="loopy" width="260">
    </picture>
  </a>
</p>

<h3 align="center">Every loop, autonomous evolution.</h3>

<p align="center">
  An open protocol for autonomous research loops.<br>
  Agents propose changes, plain code keeps only what beats the record, within a budget you set.
</p>

<p align="center">
  <a href="https://loopy.systems/">loopy.systems</a> ·
  <a href="SPEC.md">Spec</a> ·
  <a href="AGENTS.md">Agent setup</a> ·
  <a href="brand/">Brand kit</a>
</p>

---

## Start

Give this to your coding agent:

```
Read github.com/technodotventures/loopy and set up a loop that improves this project.
```

It will follow [AGENTS.md](AGENTS.md): work out what "better" means for your project, write a `loopy.yml`, add the runner, and open one pull request for you to review. Nothing runs until you merge it.

## How it works

Each cycle runs six stages. Agents do the reading, proposing, experimenting and reporting. The decision to keep or revert a change is made by plain code, never by the agent that wrote it.

| Stage | What happens |
| --- | --- |
| **Listen** | Issues, papers, releases and feedback become scored signals |
| **Propose** | The best signals become proposals with a hypothesis and a cost |
| **Prove** | An agent edits, scores and logs until it beats the current version or runs out of budget |
| **Decide** | Deterministic gates return `keep`, `revert` or `needs-human` |
| **Ship** | Kept changes merge, or wait for a code owner |
| **Report** | Sealed scores, a cycle report, and lessons for the next lap |

One file, `loopy.yml`, declares the whole loop: cadence, budget, sources, what agents may touch, what counts as better, and who approves changes to any of it.

## Guardrails

- **Humans own the scorer.** Agents can never edit the evaluators, gates, budget or manifest.
- **The runner must enforce spending limits** before and during each run. The reference tools check one experiment against the configured caps. Your runner must account for earlier spending across experiments, cycles and days.
- **Every change has a reason**, linked back to the signals that caused it.
- **Experiments open as draft PRs.** Auto-merge is off by default. To enforce review in GitHub, enable required code owner approval in your branch rules.
- **Run locally or on GitHub.** Give the stage prompts to your coding agent or use the GitHub Agentic Workflows templates.

## What's in this repo

| Path | What it is |
| --- | --- |
| [`SPEC.md`](SPEC.md) | The protocol, v0.1 |
| [`AGENTS.md`](AGENTS.md) | Step-by-step setup for coding agents |
| [`schema/`](schema/) | JSON Schemas for `loopy.yml`, the records and the public feed |
| [`examples/`](examples/) | Example manifests, from the smallest loop to software-factory recipes for self-improving skills and model benchmarking |
| [`templates/`](templates/) | Starter `loopy.yml`, the `.loopy/` folder, stage prompts, gh-aw workflows, labels |
| [`tools/`](tools/) | `validate.py` checks manifests, `evaluate.py` scores candidates and `decide.py` applies the gates |
| [`brand/`](brand/) | Wordmark, icon and badges |
| [`docs/`](docs/) | The website |

## Autonomously improving with Loopy

| Project | What it is | Cadence |
| --- | --- | --- |
| [Smartware](https://smartware.software) | Self-improving memory for agents and apps | Weekly |
| [expresso](https://expresso.build) | The language for agents that act | Weekly |
| [Loopy](https://loopy.systems) | Its own website, scored against this spec | Weekly |

Running Loopy on your project? Add a badge:

```markdown
[![Autonomously improving with Loopy](https://raw.githubusercontent.com/technodotventures/loopy/main/brand/badges/improving-dark.svg)](https://github.com/technodotventures/loopy)
```

More badges in [`brand/`](brand/).

## Status

v0.1 is a draft. This repository includes the Python reference tools, [local stage prompts](templates/dot-loopy/stages/) and a [GitHub Actions binding](templates/gh-aw/). The [roadmap](SPEC.md#13-roadmap) covers the CLI and dedicated adapters.

To check a manifest locally, follow the [development setup](CONTRIBUTING.md#send-a-pull-request), then run `python tools/validate.py path/to/loopy.yml`. Validation does not start a cycle.

Requests and ideas are welcome: open an issue with the **Loopy request** form and the loop will pick it up.

## Licence

[Apache-2.0](LICENSE). Built by [Techno Ventures](https://techno.ventures).
