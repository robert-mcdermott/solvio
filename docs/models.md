# Models and reasoning

The toolbar selects the provider and model for the next answer. A researcher can choose a reasoning level when the server advertises one. The worker checks that the route, endpoint, model and setting still match the queued request. Secrets stay in the server environment. Only completed turns from the same route and endpoint are reused. Changing the model starts a separate context inside the chat.

## Machine policy

Set `SOLVIO_CLOUD_ONLY=1` in the deployment's ignored `.env` for machines without local inference capacity. Restart web and worker processes. This restricts the model list, rejects a local default, and checks the destination before inference. The footer reads **Cloud only**. The process environment takes precedence over the file.

- Ollama may run on localhost as a gateway. Cloud-only mode requires a cloud-tagged model and a matching entry from `/api/tags` with a remote model and `remote_host` equal to `https://ollama.com`. Missing metadata blocks the model call. Never install local weights to resolve a cloud selection issue.
- OpenAI-compatible and Anthropic endpoints must use HTTPS and resolve to public addresses in this mode. Bedrock uses its regional SDK endpoint. An operator must still confirm that a custom gateway routes to the desired cloud provider.
- On other hardware with sufficient memory, leave this flag unset or set it to `0` to permit installed Ollama models and private compatibility endpoints. An installation can serve both local and remote models. Local inference does not disable external search.

### Server deployments with local inference

Model IDs come from the deployment catalog. Solvio accepts arbitrary model IDs supported by the configured text streaming protocol. It does not require a specific vendor or install model weights. A model that cannot follow structured planning instructions may still be used in Fast chat. For a separately provisioned server, test the actual model's streaming and search behavior first. For example, the following optional route uses the server’s own Ollama instance.

```toml
[[models]]
id = "server-model"
provider = "ollama"
model = "replace-with-the-installed-model-tag"
levels = []
```

See the [server evaluation plan](product.md#server-model-evaluation) for the proposed MedGemma 2 comparison. Keep models and credentials out of source control.

## Configure multiple providers

Retain the default route in `.env`. Copy [models.example.toml](../models.example.toml) to `.solvio/models.toml`, keep only supported routes and set `SOLVIO_MODELS_FILE=.solvio/models.toml` for both services. Use unique IDs. Set each requested `api_key_env` variable in the server environment. The sample model IDs are illustrative, and access depends on your account and region. Restart both processes together. Only expose a model after a successful test against its actual deployment.

| Protocol | Wire setting | Policy |
| --- | --- | --- |
| [Ollama](https://docs.ollama.com/capabilities/thinking) | `think` | Use `off` and `on` for boolean controls, or the exact supported names for graded models. Check the model's thinking metadata. An accepted request alone does not prove a named level took effect. |
| [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) | `reasoning_effort` | Only list the model's supported values. Compatible gateways may accept a subset or no levels. |
| [Anthropic Messages](https://platform.claude.com/docs/en/build-with-claude/effort) | `thinking.type=adaptive` and `output_config.effort` | Use only with adaptive-thinking models. |
| [Bedrock Claude](https://docs.aws.amazon.com/bedrock/latest/userguide/claude-messages-adaptive-thinking.html) | `additionalModelRequestFields` | Pass adaptive thinking and the model-specific effort setting through ConverseStream. |
| [Bedrock Nova 2 Lite](https://docs.aws.amazon.com/nova/latest/nova2-userguide/extended-thinking.html) | `reasoningConfig.maxReasoningEffort` | Low, medium and high. Omit inference configuration for high. |

The selected effort applies to answer synthesis. Planning and citation checks use separate budgets. Default omits the effort field for synthesis. Higher effort may increase latency and cost. The interface and Markdown transcript report the requested setting. No private reasoning tokens are rendered or saved. Set `levels=[]` on an extra model or an empty `SOLVIO_REASONING_LEVELS` on the primary route to hide controls. For unrecognized deployments, declare supported values explicitly. Treat this list as an operator assertion and verify it before rollout.

## Evidence and review

The [search configuration](search.md) controls the PubMed route and permitted services. The registry includes PubMed abstracts via NCBI or Europe PMC, open-access PubMed Central excerpts via [Europe PMC](https://europepmc.org/RestfulWebService), [ClinicalTrials.gov](https://clinicaltrials.gov/data-api/api), [OpenAlex](https://help.openalex.org/api/), [Semantic Scholar](https://www.semanticscholar.org/product/api), [NCBI Gene](https://www.ncbi.nlm.nih.gov/gene/), [GEO](https://www.ncbi.nlm.nih.gov/geo/info/geo_paccess.html), [UniProt](https://www.uniprot.org/help/advanced_search), [Ensembl](https://rest.ensembl.org/documentation/info/symbol_lookup), [Reactome](https://reactome.org/ContentService/), [Open Targets](https://platform-docs.opentargets.org/data-access/graphql-api) and [ChEMBL](https://www.ebi.ac.uk/chembl/api/data/docs). Optional API keys for OpenAlex and Semantic Scholar are named in the environment example. Some services enforce shared rate limits. Search history records outages and the subset retained for review. Several annotation services return a bounded page count only.

Deep research checks up to eight numbered claim and source pairs with the same model. It requires a matching passage from the cited record before displaying possible support or conflict. Whitespace is normalized. A matched passage confirms the text is present, while the interpretation remains a model judgment. Missing quotations, unsupported identifiers and unparseable judgments require manual review. Results omit uncited claims. This is exploratory evidence review and does not establish completeness, causality or clinical validity.
