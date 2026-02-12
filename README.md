# jira-cli

Minimal Jira Cloud CLI for reading and writing issues.

## Run Locally (No Install Needed)

From the repo root:

macOS/Linux:

```
./jira --help
```

Windows (cmd):

```bat
.\jira.cmd --help
```

Windows (PowerShell):

```powershell
.\jira.ps1 --help
```

### Run from anywhere

macOS/Linux:

One command (recommended):

```bash
bash ./scripts/setup-local.sh
```

Manual:

```
mkdir -p "$HOME/.local/bin"
ln -sf "$(pwd)/jira" "$HOME/.local/bin/jira"
echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.zshrc"  # or ~/.bashrc
```

Windows (cmd), from repo root:

One command (recommended):

```bat
.\scripts\setup-local.cmd
```

PowerShell alternative:

```powershell
.\scripts\setup-local.ps1
```

Manual:

```bat
mkdir "%USERPROFILE%\bin"
copy /Y jira.cmd "%USERPROFILE%\bin\jira.cmd"
```

Then open a new terminal and use:

```
jira --help
```

## Optional Package Install

```
python3 -m pip install .
```

This installs both `jira-cli` and `jira` commands.

## Auth

Save credentials once (stored at `~/.config/jira-cli/config.json` with 0600 perms):

```
jira auth set --site https://itci.atlassian.net --email you@company.com --token YOUR_TOKEN
```

You can also use env vars (take precedence):

- `JIRA_SITE`
- `JIRA_EMAIL`
- `JIRA_TOKEN`

## Examples

```
# JSON output (global flag)
jira --json auth set --site https://itci.atlassian.net --email you@company.com --token YOUR_TOKEN

# Who am I
jira auth whoami

# Search
jira issue search --jql "project=ABC AND status!=Done" --max-results 20
jira issue search --jql "project=ABC" --fields key,summary,status
jira issue search --jql "project=ABC" --fields all

# Get issue
jira issue get --key ABC-123

# Create issue
jira issue create --project ABC --type Task --summary "Test" --description "Hello from CLI"

# Edit issue
jira issue edit --key ABC-123 --summary "New title" --description "Updated description"
jira issue edit --key ABC-123 --fields-json '{"priority":{"name":"High"}}'

# Delete issue
jira issue delete --key ABC-123

# Attachments
jira issue attach --key ABC-123 --file ./log.txt --file ./screenshot.png
jira issue attachment get --id 10001 --output ./screenshot.png

# Assign/unassign
jira issue assign --key ABC-123 --self
jira issue assign --key ABC-123 --account-id 5d1234abcd5678ef90123456
jira issue assign --key ABC-123 --user-query "alice@example.com"
jira issue assign --key ABC-123 --unassign

# User search (accountId lookup)
jira user search --query "alice@example.com"
jira user search --query "Alice" --max-results 5

# Comment
jira issue comment --key ABC-123 --body "On it."
jira issue comment --key ABC-123 --body-adf --body '{"body":{"type":"doc","version":1,"content":[{"type":"paragraph","content":[{"type":"text","text":"Link","marks":[{"type":"link","attrs":{"href":"https://example.com"}}]}]}]}}'

# Comment list/get/edit/delete
jira issue comments --key ABC-123
jira issue comment-get --key ABC-123 --id 10001
jira issue comment-edit --key ABC-123 --id 10001 --body "Updated comment"
jira issue comment-delete --key ABC-123 --id 10001

# List transitions
jira issue transitions --key ABC-123

# Transition by name
jira issue transition --key ABC-123 --to "In Progress"

# Worklog
jira issue worklog add --key ABC-123 --time-spent "1h 30m" --comment "Investigated root cause."

# List boards
jira board list
jira board list --project ABC
jira board list --type scrum --max-results 25
jira board list --with-icons
jira board list --all
```
