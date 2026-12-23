# Documentation

## Run and develop

| Task | Start here |
|---|---|
| Develop with sample data and no Google account | [Local demo](../README.md#develop-without-google) |
| Install tools and start LangTut | [Setup](../README.md#local-setup) · [Google sign-in](../README.md#run-the-app) · [Audio credentials](../README.md#enable-audio) |
| Run checks or change dependencies | [Tests](testing.md#checks) · [Toolchain](testing.md#toolchain-and-dependencies) · [Hooks](testing.md#git-hooks) |
| Work on the app | [Code map](architecture.md#runtime-and-code-map) · [Data ownership](architecture.md#data-ownership-and-study-state) · [Practice activity](architecture.md#practice-activity) · [Login and Sheets](architecture.md#identity-sessions-and-sheets-access) |
| Debug playback | [Mobile autoplay](audio.md#mobile-autoplay) · [Caching](audio.md#caching) · [Device checks](audio.md#manual-verification-checklist) |
| Try the public MCP demo | [Tool contract](mcp.md#tool-contract) · [Local testing](mcp.md#local-testing) |
| Merge or release changes | [Required CI checks](testing.md#continuous-integration) · [Railway](deployment.md#runtime-and-configuration) · [Verification](deployment.md#healthcheck-and-release-verification) · [Auth migration](deployment.md#auth-cutover) |

[AGENTS.md](../AGENTS.md) covers project rules and operational permissions.
Keep private targets in gitignored `operations.local.md` and local credential
choices in gitignored `credentials.md`. Verify production separately.

## Proposals

- [AI-native vocabulary and MCP](ai-native-mcp.md) covers private access, vocabulary storage and ChatGPT authoring.
- [Path to GA](path-to-ga.md) covers onboarding, beta, public release and iPhone options.
