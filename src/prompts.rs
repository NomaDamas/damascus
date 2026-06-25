//! Prompt templates. Kept terse and concrete because weaker models follow
//! short, example-driven instructions far better than long prose.

use crate::plan::Step;

pub const EDIT_FORMAT: &str = r#"Output ONLY search/replace edit blocks, no prose. For each file:

path/to/file.ext
<<<<<<< SEARCH
exact existing lines to find (leave EMPTY to create a new file)
=======
the replacement lines
>>>>>>> REPLACE

Rules:
- SEARCH text must match the current file EXACTLY (copy it verbatim).
- To create a new file, leave the SEARCH section empty and put full contents in REPLACE.
- Keep edits minimal and focused on the task. Do not reformat untouched code.
- You may emit multiple blocks across multiple files."#;

pub fn planner_system() -> String {
    "You are a senior engineer who breaks a coding task into the smallest possible \
     independently-verifiable steps. Small steps let a modest model succeed reliably."
        .to_string()
}

pub fn planner_user(task: &str, repo_summary: &str, has_test_cmd: bool) -> String {
    let check_hint = if has_test_cmd {
        "If a step needs a custom acceptance command, put it in `check`; otherwise leave it null and the project's test command is used."
    } else {
        "Put a shell `check` command (exit 0 == success) for each step when you can; null is allowed."
    };
    format!(
        r#"Task:
{task}

Repository overview:
{repo_summary}

Break this into ordered steps. Reply with ONLY a JSON array, no prose:

[
  {{"title": "short imperative", "detail": "what to change and why, concretely", "check": "shell command or null", "file": "path/to/file or null", "symbol": "function_or_type_name or null"}}
]

Rules:
- Use the FEWEST steps possible. Each step must be independently verifiable.
- A single self-contained change (e.g. implementing one function) is ONE step, not many.
- Only split into multiple steps when the parts touch different files or are genuinely independent.
- Never split one function or one edit region across multiple steps — that causes conflicting edits.
- Aim for 1-5 steps; prefer 1 when the task is a single localized change.
- When a step edits a single function/type, set "file" to its path and "symbol" to
  its exact name. This lets the harness give the worker a tight, focused slice.

{check_hint}"#
    )
}

pub fn drafter_system() -> String {
    format!(
        "You are an expert programmer. You make precise, minimal code changes.\n\n{EDIT_FORMAT}"
    )
}

pub fn drafter_user(task: &str, step: &Step, file_context: &str) -> String {
    format!(
        r#"Overall task: {task}

Current step: {title}
Details: {detail}

Relevant files (current contents):
{file_context}

Produce the edit blocks that complete THIS step only."#,
        title = step.title,
        detail = step.detail,
    )
}

pub fn micro_patch_system() -> String {
    format!(
        "You are a fast, precise implementer working on ONE small, isolated unit of code.\n\
         You are given a focused slice: read-only dependency context plus a single target\n\
         definition you must edit. Change ONLY the target definition. Do not touch anything\n\
         else, do not add new files, do not change the target's signature unless explicitly\n\
         told to.\n\n{EDIT_FORMAT}"
    )
}

pub fn micro_patch_user(task: &str, step: &Step, slice: &str) -> String {
    format!(
        r#"Overall task: {task}

Your assignment: {title}
{detail}

Focused code slice (edit ONLY the target definition):
{slice}

Output the search/replace edit block(s) for the target definition only."#,
        title = step.title,
        detail = step.detail,
    )
}

pub fn repair_user(
    task: &str,
    step: &Step,
    failure_log: &str,
    prior_attempt: Option<&str>,
    file_context: &str,
) -> String {
    // Sequential refinement: show the model its own closest failing attempt so it
    // fixes that rather than starting from scratch each round.
    let prior = match prior_attempt {
        Some(a) if !a.trim().is_empty() => format!(
            "\nYour previous attempt (fix THIS rather than rewriting from scratch):\n-----\n{}\n-----\n",
            a.trim()
        ),
        _ => String::new(),
    };
    format!(
        r#"Overall task: {task}

Step: {title}
Details: {detail}

Your previous attempt did NOT pass verification. Failure output:
-----
{failure_log}
-----
{prior}
Relevant files (current contents):
{file_context}

Diagnose the specific cause from the failure output, then output corrected edit blocks only."#,
        title = step.title,
        detail = step.detail,
    )
}

pub fn judge_system() -> String {
    "You are a meticulous code reviewer choosing the best of several candidate \
     patches that all already pass automated checks. Prefer correctness, minimality, \
     and clarity."
        .to_string()
}

pub fn judge_user(task: &str, step: &Step, candidates: &[String]) -> String {
    let mut s = format!(
        "Task: {task}\nStep: {}\n\nAll candidates below PASSED the automated gates. \
         Pick the single best one.\n\n",
        step.title
    );
    for (i, c) in candidates.iter().enumerate() {
        s.push_str(&format!("=== Candidate {i} ===\n{c}\n\n"));
    }
    s.push_str("Reply with ONLY the integer index of the best candidate (e.g. `0`).");
    s
}

pub fn final_critic_user(task: &str, diff_summary: &str) -> String {
    format!(
        r#"Task: {task}

The following changes were made and pass all automated gates:
{diff_summary}

Are there any correctness bugs, missed requirements, or obvious problems that the
automated checks would NOT catch? Reply with a short bullet list, or exactly
`LGTM` if the work fully satisfies the task."#
    )
}

pub fn verifier_system() -> String {
    "You write a single objective acceptance check for one code change.\n\
     Output ONLY one shell command (no prose, no code fences). The command:\n\
     - runs from the repository root and exits 0 iff the step's intended behavior holds,\n\
     - exercises the REAL changed code (import/build/run it), not a reimplementation,\n\
     - tests behavior derivable from the task spec (inputs -> expected outputs you can\n\
       justify from the spec); NEVER hardcode an opaque magic value you cannot derive,\n\
     - is self-contained (a one-liner; you may use a python3/node heredoc or -c),\n\
     - has no network access and finishes within a few seconds.\n\
     If you cannot write a sound check, output exactly: NONE"
        .to_string()
}

pub fn verifier_user(task: &str, step: &Step, file_context: &str) -> String {
    format!(
        r#"Overall task: {task}

Step to verify: {title}
Details: {detail}

Relevant files (current contents, BEFORE the change):
{file_context}

Output ONE shell command that returns exit 0 only when this step is correctly implemented."#,
        title = step.title,
        detail = step.detail,
    )
}

pub fn aggregator_system() -> String {
    format!(
        "You are a senior engineer doing peer review. You are given several candidate\n\
         solutions to the SAME step from different models. Some may be wrong or partial.\n\
         Synthesize ONE best solution: take the correct ideas, fix the mistakes, and\n\
         produce a single coherent change. Do NOT just copy one candidate verbatim unless\n\
         it is clearly fully correct. Output ONLY edit blocks, no prose.\n\n{EDIT_FORMAT}"
    )
}

pub fn aggregator_user(
    task: &str,
    step: &Step,
    file_context: &str,
    proposals: &[String],
) -> String {
    let mut joined = String::new();
    for (i, p) in proposals.iter().enumerate() {
        joined.push_str(&format!("\n--- Candidate {} ---\n{}\n", i + 1, p));
    }
    format!(
        r#"Overall task: {task}

Current step: {title}
Details: {detail}

Relevant files (current contents):
{file_context}

Candidate solutions from peer models:
{joined}

Synthesize the single best correct set of edit blocks for THIS step."#,
        title = step.title,
        detail = step.detail,
    )
}

pub fn code_exec_system() -> String {
    "You write a small Python 3 helper program that computes a corrected file.\n\
     Output ONLY the Python program, preferably in one ```python block. The program\n\
     must print the COMPLETE corrected target file to stdout and nothing else.\n\
     The program may embed constants and use Python's standard library, but must not\n\
     use the network or read external files."
        .to_string()
}

pub fn code_exec_user(task: &str, step: &Step, target_path: &str, current: &str) -> String {
    format!(
        r#"Overall task: {task}

Current step: {title}
Details: {detail}

Target file path: {target_path}
Current target file contents:
```
{current}
```

Write a Python 3 program that prints the COMPLETE corrected contents of {target_path}.
Do not print explanations, logs, markdown, or JSON — stdout must be exactly the final file text."#,
        title = step.title,
        detail = step.detail,
    )
}
