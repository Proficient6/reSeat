# Contributing

Start from the reviewed foundation commit on main. After the team shares a remote, clone it once per machine. Run the README checks. Create your branch with `git switch -c feature/optimizer`, substituting backend, frontend or qa for your workstream. Read the root and module instructions before opening a task.

Keep each PR focused on one behavior. Review `git status`, `git diff` and the staged diff. Record the commands you ran, observed results and outstanding problems in the PR template. Request another teammate's review and passing CI. M2 coordinates integration. Shared contract edits need review from every affected owner, with fixtures and consumers updated together.

Integrate daily. Save your work, fetch origin, merge origin/main into your branch and resolve conflicts with the affected owners. Re-run checks before requesting review. After setup, use PRs for main and preserve shared history.
