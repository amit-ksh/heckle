# Heckle CI gate

This composite action replays the selected agent's locked tests and writes the result to the GitHub job summary. The job fails if a test regresses, the check ends in an error, or the timeout expires.

Create a workspace API key as a Team workspace admin and save it as the repository secret `HECKLE_API_KEY`. Set the repository variables `HECKLE_API_URL` to your HTTPS API URL and `HECKLE_AGENT_ID` to the agent ID. This workflow assumes you have copied `examples/github-action/` into the repository.

```yaml
name: Heckle CI gate
on:
  pull_request:

jobs:
  heckle:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: ./examples/github-action
        with:
          api-url: ${{ vars.HECKLE_API_URL }}
          api-key: ${{ secrets.HECKLE_API_KEY }}
          agent-id: ${{ vars.HECKLE_AGENT_ID }}
          timeout-minutes: '10'
```

GitHub does not provide the repository secret to pull requests from forks.
