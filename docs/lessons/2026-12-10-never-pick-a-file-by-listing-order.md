# Never pick a file by listing order

A test read `os.listdir(".github/workflows")[0]` to find "the CI file". With one workflow that was fine. When declare-app.yml was added, which file came first depended on the runner's filesystem, so main CI went red on a tree that had passed on the PR.

Rule: a test that needs one file names it. A check that holds only for some listing orders is a flake waiting for the next file. When a directory gains a second file, grep for every `listdir(...)[0]` on it. A guard test now does that on every CI run.
