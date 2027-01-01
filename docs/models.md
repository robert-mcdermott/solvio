# Models and reasoning

The toolbar selects the provider and model for the next answer. A researcher can choose a reasoning level when the server advertises one. The worker checks that the route, endpoint, model and setting still match the queued request. Secrets stay in the server environment. Only completed turns from the same route and endpoint are reused. Changing the model starts a separate context inside the chat.

## Choose the first model

Solvio works with Anthropic, OpenAI, AWS Bedrock, Ollama and OpenAI-compatible services. You need only one of them, and Ollama is optional. [Choose a model](system.md#choose-a-model) has the lines to copy for each.

## Context windows

Set `SOLVIO_CONTEXT_WINDOW` for the default route or `context_window` in each additional `[[models]]` entry. Use the token capacity of the deployed endpoint, between 4,096 and 10,000,000. Restart the web service and worker together. Leaving it unset shows an unknown limit. This setting controls Solvio's budget and cannot increase a deployment's capacity.

Solvio estimates one token per three UTF-8 bytes plus message overhead. It reserves 4,096 tokens for an ordinary reply or 16,384 with reasoning enabled or left at the default on a reasoning route. Planning reserves 512 or 2,048 tokens. Extracting passages, checking a whole answer and screening reserve between 2,048 and 16,384. Writing a program reserves 16,384 or 32,768, and each image it sends counts as 4,800. Each reserve is capped at half the configured window. These estimates do not guarantee a provider token count or generation length. Evidence and system instructions also consume space. The worker removes oldest whole dialogue pairs first. If required input plus the reserve still exceeds the estimate, the call stops before inference. Try a smaller request or another approved deployment. See [reviewed compaction](research.md#what-the-model-sees).

## Models that can see images

Two features need a model that can see images: [questions about a picture](data-library.md#ask-about-a-picture) in Files, and programs whose [figures the model looks at](generated-analysis.md#figures) before it answers. Solvio decides for each route whether to send images.

| Route | Images are sent |
| --- | --- |
| Claude, from Anthropic or Bedrock | Yes |
| OpenAI’s own endpoint | For GPT-5 and GPT-6 models, o3 and o4-mini |
| Ollama | If Ollama lists `vision` among the model’s capabilities |
| Other Bedrock models and compatible gateways | No, unless you say so |

To change this, set `images = true` or `images = false` in the model’s `[[models]]` entry, or `SOLVIO_MODEL_IMAGES=1` or `0` for the default route. Restart the web service and worker together. If a provider rejects a request with figures, Solvio repeats it without them and notes that in the answer. A question about a picture stops instead and asks for another model. The setting doesn’t affect a lab’s approval of a model.

## Production model routes

Ollama is optional. Configure the deployment your organization approves. Solvio sends reviewed analysis summaries and chat briefs as text through the selected adapter. A chart in the transcript requires no image upload or vision capability. The exceptions are [pictures that you ask about](data-library.md#ask-about-a-picture) and a program that the model writes, whose [figures it can look at](#models-that-can-see-images).

For an [Azure OpenAI v1 deployment in Microsoft Foundry](https://learn.microsoft.com/en-us/azure/foundry/openai/api-version-lifecycle) supporting streaming Chat Completions and bearer authentication, use the OpenAI protocol and supply the deployment name. For example, add this to the model catalog and set the secret on the server.

```toml
[[models]]
id = "foundry"
provider = "openai"
base_url = "https://YOUR-RESOURCE-NAME.openai.azure.com/openai/v1"
model = "YOUR-DEPLOYMENT-NAME"
api_key_env = "AZURE_OPENAI_API_KEY"
levels = []
```

Verify access, streaming and limits with synthetic data on your deployment before enabling it for a lab. This adapter uses a configured secret. Solvio does not renew Azure identity tokens. For native OpenAI, Anthropic and AWS Bedrock routes see the [model examples](../models.example.toml).

## Choose a citation reviewer

In **Deep research** or **Investigation**, choose **Citation reviewer** above the question. **Answer model** is the default. If your workspace offers another route, select it for a second assessment of this answer. Set **Reviewer reasoning** independently when the reviewer supports it. **Off** disables extra reasoning, and **Default** uses the provider setting. Solvio initially selects **Off** when allowed and **Default** otherwise.

- Check the destination before sending. The reviewer receives up to eight cited claim and source pairs. It receives the claim text, citation numbers, source types and excerpts. For an approved [whole-answer check](search.md#check-the-whole-answer) that includes claim checks, the reviewer also receives the question, draft, numbered claims, public study excerpts, publication details and flagged record numbers. An approved [revision check](search.md#verify-a-revised-conclusion) sends the revised answer with the question and evidence in a separate call. It receives no chat history, attachments or project notes as separate inputs. Claims may repeat material from any of them.
- The reviewer replaces the existing citation check. The answer model still plans searches, selects study passages and writes the answer. Each call uses its own route's rates. An independent route can point to the same underlying model, and agreement cannot establish accuracy.
- **Reset** returns to the answer model. After submission, the next question starts with the answer model again. Retrying a turn restores its reviewer for inspection. Changing the answer route does not redirect an explicitly chosen reviewer.
- Open **Citation review** and inspect potential conflicts against the cited passages. An approved investigation can revise its draft once before display. The chat, Markdown transcript and citation CSV identify the selected reviewer and reasoning. **Model usage** shows calls that reported usage or were metered. A question without eligible citations may skip review.
- Both models and their reasoning settings must be available in the workspace. A changed reviewer destination or revoked permission blocks the run. Solvio never substitutes another reviewer. Citation review allows 75 seconds and a whole-answer check allows 135 seconds within the overall worker budget. A timeout leaves the answer available for manual inspection. An interrupted call may still incur charges.

## Recheck citations

If the reviewer times out or you want a second opinion, open **Recheck citations** under **Citation review** or [**Claim review**](search.md#review-multi-step-claims) below the original answer. Confirm the reviewer, reasoning level and destination, then select **Run citation check**. Each check counts as a new request and can incur a model charge. Solvio never retries automatically.

The new entry uses the same saved claims, record numbers and excerpts. It skips search, study extraction and answer generation. Use **View original answer** to compare the two reviews. A changed verdict shows the first assessment alongside the new one. Check the passage yourself before relying on either assessment. Start a fresh search if you need newer evidence.

This option requires a completed answer with saved reviewer settings, an unchanged project and search policy, and at least one eligible citation. Study reviews keep their original evidence selection. Web snippets and records with publication alerts remain manual checks. To repeat a check, return to the original answer.

## Machine policy

Set `SOLVIO_CLOUD_ONLY=1` in the deployment's ignored `.env` for machines without local inference capacity. Restart web and worker processes. This restricts the model list, rejects a local default, and checks the destination before inference. The footer reads **Cloud only**. The process environment takes precedence over the file.

- Ollama may run on localhost as a gateway. Cloud-only mode requires a cloud-tagged model and a matching entry from `/api/tags` with a remote model and `remote_host` equal to `https://ollama.com`. Missing metadata blocks the model call. Never install local weights to resolve a cloud selection issue.
- OpenAI-compatible and Anthropic endpoints must use HTTPS and resolve to public addresses in this mode. Bedrock uses its regional SDK endpoint. An operator must still confirm that a custom gateway routes to the desired cloud provider.
- On other hardware with sufficient memory, leave this flag unset or set it to `0` to permit installed Ollama models and private compatibility endpoints. An installation can serve both local and remote models. Local inference does not disable external search.

### Server deployments with local inference

Model IDs come from the deployment catalog. Solvio accepts arbitrary model IDs supported by the configured text streaming protocol. It does not require a specific vendor or install model weights. A model that cannot follow structured planning instructions may still be used in model-only chat. For a separately provisioned server, test the actual model's streaming and search behavior first. For example, the following optional route uses the server’s own Ollama instance.

```toml
[[models]]
id = "server-model"
provider = "ollama"
model = "replace-with-the-installed-model-tag"
levels = []
```

The [server evaluation plan](product.md#server-model-evaluation) lists what to measure before you offer a local model. Keep models and credentials out of source control.

## Configure multiple providers

The server reads `.env` at the repository root. Values already set in the process environment take precedence. `SOLVIO_PROVIDER` and `SOLVIO_MODEL` select the default, which takes its key from `SOLVIO_API_KEY`. The picker lists that default plus routes enabled by the operator, subject to cloud and lab policy.

To add Claude or OpenAI models at the provider’s own endpoint, set `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` as a server secret and add the model IDs your account can access to `.env`. AWS Bedrock models need no key here. They use the server’s AWS credentials and `AWS_REGION`. For example

```dotenv
SOLVIO_ANTHROPIC_MODELS=claude-haiku-5-5,claude-sonnet-5-5
SOLVIO_OPENAI_MODELS=gpt-6.2-sol
SOLVIO_BEDROCK_MODELS=us.anthropic.claude-haiku-5-5,us.anthropic.claude-sonnet-5-5
```

A key alone leaves the picker unchanged. These entries work alongside a TOML catalog and use the IDs `anthropic-<model>`, `openai-<model>` and `bedrock-<model>`, with any colon in a Bedrock name replaced by a hyphen. List a model in one place only, or it appears twice.

For Bedrock, use the inference profile ID that AWS shows for your region, such as `us.anthropic.claude-haiku-5-5`. To see them, run `aws bedrock list-inference-profiles --region us-west-2`. An ARN goes in the TOML catalog.

OpenAI models must support Chat Completions, which leaves out the `pro` models. Whether OpenAI keeps the requests depends on your project’s **API call logging** setting there. Solvio was tried with GPT-6.2 Sol in chat, PubMed research and [generated analyses](accuracy.md#question-set). Test other models before you offer them. Keep paid routes limited to authorized users. Restart the app and any separate workers with the same environment, then reload the page. Check the provider and model shown above the chat.

Use TOML for additional Ollama models, custom endpoints, rates, context windows, reasoning settings or a second AWS region.

Retain the default route in `.env`. Copy [models.example.toml](../models.example.toml) to `.solvio/models.toml`, keep only supported routes and set `SOLVIO_MODELS_FILE=.solvio/models.toml` for both services. Use unique IDs. Set each requested `api_key_env` variable in the server environment. The sample model IDs are illustrative, and access depends on your account and region. Restart both processes together. Only expose a model after a successful test against its actual deployment.

| Protocol | Wire setting | Policy |
| --- | --- | --- |
| [Ollama](https://docs.ollama.com/capabilities/thinking) | `think` | Use `off` and `on` for boolean controls, or the exact supported names for graded models. Check the model's thinking metadata. An accepted request alone does not prove a named level took effect. |
| [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) | `reasoning_effort` | Only list the model's supported values. Compatible gateways may accept a subset or no levels. |
| [Anthropic Messages](https://platform.claude.com/docs/en/build-with-claude/effort) | `thinking.type=adaptive` and `output_config.effort` | Use only with adaptive-thinking models. |
| [Bedrock Claude](https://docs.aws.amazon.com/bedrock/latest/userguide/claude-messages-adaptive-thinking.html) | `additionalModelRequestFields` | Pass adaptive thinking and the model-specific effort setting through ConverseStream. |
| [Bedrock Nova 2 Lite](https://docs.aws.amazon.com/nova/latest/nova2-userguide/extended-thinking.html) | `reasoningConfig.maxReasoningEffort` | Low, medium and high. Omit inference configuration for high. |

For direct Anthropic routes, Solvio recognizes [Claude Haiku 5.5](https://platform.claude.com/docs/en/models/haiku-5-5/overview) (`claude-haiku-5-5`), [Claude Sonnet 5.5](https://platform.claude.com/docs/en/models/sonnet-5-5/overview) (`claude-sonnet-5-5`) and Claude Sonnet 5.6 (`claude-sonnet-5-6`). All offer low, medium, high, xhigh and max effort. Operators can restrict these per route. A model can decline a request under its provider’s safety policy. Solvio reports that and keeps the question so you can reword it or choose another model. Anthropic notes a [broader biology safeguard](https://platform.claude.com/docs/en/models/sonnet-5-6/whats-new-sonnet-5-6#biology-safeguards) in Sonnet 5.6. In our tests it declined an ordinary IC50 question about a dose-response file every time, while Haiku 5.5 and Sonnet 5.5 accepted it. Prefer Sonnet 5.5 for biology.

The selected effort applies to answer synthesis. Planning, passage selection and citation checks use separate budgets. Default omits the effort field for synthesis. Higher effort may increase latency and cost. The interface and Markdown transcript report the requested setting. No private reasoning tokens are rendered or saved. Set `levels=[]` on an extra model or an empty `SOLVIO_REASONING_LEVELS` on the primary route to hide controls. For unrecognized deployments, declare supported values explicitly. Treat this list as an operator assertion and verify it before rollout.

## Usage and cost estimates

Open **Model usage** in a chat to inspect the provider's reported input and output tokens for search planning, the answer and citation review. These details also appear in the Markdown export. Related terms shows its own call on the results screen. [Data chat](chat-analysis.md#ask-about-a-table) shows usage for an optional model plan during review. Browser suggestions and calculations use no model calls. An answer without usage data has no panel.

Lab owners can open **Workspaces → Limits → Model usage today**. Each row groups calls by configured route, provider and model since midnight UTC. Reopen the panel to refresh. One accepted question can make several calls. The daily request limit still counts the question once. The panel shows how many calls reported both counts and how many lack an estimate. Partial token totals include only reported values.

### Configure prices

By default no prices are assumed. For the default route, supply both `SOLVIO_INPUT_USD_PER_MILLION` and `SOLVIO_OUTPUT_USD_PER_MILLION`. For additional routes, set `input_usd_per_million` and `output_usd_per_million` inside each model entry as shown in [models.example.toml](../models.example.toml). Use nonnegative decimal values with up to six decimal places. Use quoted strings in TOML for small rates. An explicit zero means a zero rate. Restart both services with matching settings.

Each estimate is the sum of input and output token counts multiplied by their respective rates, divided by one million. Solvio stores the resulting USD estimate at call time. Later rate edits leave earlier estimates unchanged. The flat-rate calculation ignores cache discounts, batch pricing, service tiers, subscription charges, taxes and other adjustments. Interrupted runs can lack final counts or whole calls. Compare against your provider's billing data before using estimates for budgeting.

| Provider | Counts used |
| --- | --- |
| [Ollama](https://docs.ollama.com/api/chat) | The final chat event supplies `prompt_eval_count` and `eval_count`. |
| [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) | Solvio requests the optional final usage chunk at the standard endpoint. It reads prompt and completion counts without adding reasoning tokens again. For a compatible gateway, opt in only if supported using `SOLVIO_STREAM_USAGE=1` or `stream_usage = true`. |
| [Anthropic Messages](https://platform.claude.com/docs/en/build-with-claude/streaming) | Solvio uses cumulative output counts and includes [cache reads and writes](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) in the input total. |
| [AWS Bedrock](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_ConverseStreamMetadataEvent.html) | Solvio reads input and output counts from ConverseStream metadata following the answer. |

The lab ledger retains a timestamp, lab, route, provider, model, stage, counts, optional estimate and run ID when applicable. It excludes prompts, text, credentials and reasoning content. Deleting a chat removes its private per-turn records while preserving the lab ledger. Ledger entries don’t expire automatically. Personal chats never contribute to lab totals.

## Daily model budgets

The budget starts off. A lab owner can open **Workspaces → Limits → Daily model budget**, enable reservations and save a daily allowance and reserve per call. Both are positive USD amounts with up to six decimal places. The reserve must fit within the allowance. Check the list of unpriced routes before enabling this. A budgeted lab cannot use a route until the operator [configures both prices](#configure-prices). Personal workspaces are unaffected.

For example, with a $10 allowance and a $0.50 reserve, two simultaneous calls hold $1. If one finishes with an estimated cost of $0.08, the lab has $9.42 available while the other call runs. A call can cost more than its reserve. **Provider charges can exceed the allowance.** Use provider billing controls for a hard spending limit.

- Solvio checks the remaining balance when accepting a request. A refusal at this step leaves the request count unchanged. A queued question does not reserve funds. It can still stop later if another call uses the remaining balance.
- Search planning, synthesis, citation review, model analysis plans and related terms each require a separate reservation. An unaffordable citation check leaves the answer available with a warning. A budget change applies to subsequent calls. It does not stop an inference already in progress.
- Each known cost replaces its hold, rounded up to the nearest millionth of a dollar. A missing usage report or interrupted call can leave the full reserve held until midnight UTC. A late report for a prior day's hold stays in the usage ledger without drawing on the new allowance.
- Initial activation includes today's previously recorded estimates. Changing settings, deleting chats or disabling and re-enabling the budget does not clear today's spend or holds. The counters reset at midnight UTC. Reopen the panel to refresh the balance.

## Evidence and review

The [search configuration](search.md) controls the PubMed route and permitted services. The registry includes PubMed abstracts via NCBI or Europe PMC, open-access PubMed Central excerpts via [Europe PMC](https://europepmc.org/RestfulWebService), [ClinicalTrials.gov](https://clinicaltrials.gov/data-api/api), [NIH RePORTER](https://api.reporter.nih.gov/), [OpenAlex](https://help.openalex.org/api/), [Semantic Scholar](https://www.semanticscholar.org/product/api), [NCBI Gene](https://www.ncbi.nlm.nih.gov/gene/), [GEO](https://www.ncbi.nlm.nih.gov/geo/info/geo_paccess.html), [cBioPortal](https://docs.cbioportal.org/web-api-and-clients/), [CELLxGENE](https://cellxgene.cziscience.com/docs/), [UniProt](https://www.uniprot.org/help/advanced_search), [Ensembl](https://rest.ensembl.org/documentation/info/symbol_lookup), [Reactome](https://reactome.org/ContentService/), [Open Targets](https://platform-docs.opentargets.org/data-access/graphql-api) and [ChEMBL](https://www.ebi.ac.uk/chembl/api/data/docs). Optional API keys for OpenAlex and Semantic Scholar are named in the environment example. Some services enforce shared rate limits. Search history records outages and the subset retained for review. Several annotation services return a bounded page count only.

Deep research and Investigation check up to eight numbered claim and source pairs with the selected reviewer. It requires a matching passage from the cited record before displaying possible support or conflict. Whitespace is normalized. A matched passage confirms the text is present, while the interpretation remains a model judgment. Missing quotations, unsupported identifiers and unparseable judgments require manual review. Approval for a revision also permits a fresh whole-answer check by the selected reviewer. Multi-step investigations also flag likely uncited statements locally. This is exploratory evidence review and does not establish completeness, causality or clinical validity.
