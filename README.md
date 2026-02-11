# jira-cli

Minimal Jira Cloud CLI for reading and writing issues.

## Install (editable)

```
python -m venv .venv
. .venv/bin/activate
pip install -e .
```

## Auth

Save credentials once (stored at `~/.config/jira-cli/config.json` with 0600 perms):

```
jira-cli auth set --site https://itci.atlassian.net --email you@company.com --token YOUR_TOKEN
```

You can also use env vars (take precedence):

- `JIRA_SITE`
- `JIRA_EMAIL`
- `JIRA_TOKEN`

## Examples

```
# JSON output (global flag)
jira-cli --json auth set --site https://itci.atlassian.net --email you@company.com --token YOUR_TOKEN

# Who am I
jira-cli auth whoami

# Search
jira-cli issue search --jql "project=ABC AND status!=Done" --max-results 20
jira-cli issue search --jql "project=ABC" --fields key,summary,status
jira-cli issue search --jql "project=ABC" --fields all

# Get issue
jira-cli issue get --key ABC-123

# Create issue
jira-cli issue create --project ABC --type Task --summary "Test" --description "Hello from CLI"

# Edit issue
jira-cli issue edit --key ABC-123 --summary "New title" --description "Updated description"
jira-cli issue edit --key ABC-123 --fields-json '{"priority":{"name":"High"}}'

# Delete issue
jira-cli issue delete --key ABC-123

# Attachments
jira-cli issue attach --key ABC-123 --file ./log.txt --file ./screenshot.png
jira-cli issue attachment get --id 10001 --output ./screenshot.png

# Assign/unassign
jira-cli issue assign --key ABC-123 --self
jira-cli issue assign --key ABC-123 --account-id 5d1234abcd5678ef90123456
jira-cli issue assign --key ABC-123 --user-query "alice@example.com"
jira-cli issue assign --key ABC-123 --unassign

# User search (accountId lookup)
jira-cli user search --query "alice@example.com"
jira-cli user search --query "Alice" --max-results 5

# Comment
jira-cli issue comment --key ABC-123 --body "On it."
jira-cli issue comment --key ABC-123 --body-adf --body '{"body":{"type":"doc","version":1,"content":[{"type":"paragraph","content":[{"type":"text","text":"Link","marks":[{"type":"link","attrs":{"href":"https://example.com"}}]}]}]}}'

# Comment list/get/edit/delete
jira-cli issue comments --key ABC-123
jira-cli issue comment-get --key ABC-123 --id 10001
jira-cli issue comment-edit --key ABC-123 --id 10001 --body "Updated comment"
jira-cli issue comment-delete --key ABC-123 --id 10001

# List transitions
jira-cli issue transitions --key ABC-123

# Transition by name
jira-cli issue transition --key ABC-123 --to "In Progress"

# Worklog
jira-cli issue worklog add --key ABC-123 --time-spent "1h 30m" --comment "Investigated root cause."

# List boards
jira-cli board list
jira-cli board list --project ABC
jira-cli board list --type scrum --max-results 25
jira-cli board list --with-icons
jira-cli board list --all
```
