# Run BRON 4 on your own computer

BRON runs in your browser. The app, PostgreSQL database and original documents stay on your computer; configured external model APIs process text for indexing and answers and may charge for usage. Your copy starts empty. No other project folders, documents, accounts or API keys are included.

## Windows: one icon

1. Install Python **3.12 or 3.13** with its Python launcher and **PostgreSQL 17**. Keep PostgreSQL running and retain the administrator password chosen during installation. Source-only downloads also need **Bun**; the BRON release ZIP includes the built interface.
2. Extract the release into a folder you can keep and write to. Double-click **Start-BRON.vbs**. If Windows Script Host is blocked, use **Start-Local.cmd**; follow your organisation's software policy.
3. The browser setup window installs missing application dependencies and, for source downloads, builds the interface. It explains missing prerequisites and displays progress/errors.
4. Choose to create a dedicated local database or connect to an existing database. For creation, enter the PostgreSQL administrator name, password and port (normally `5432`). BRON creates its own database, role/password and encryption key. It does not save the administrator password. An empty existing database must allow BRON to create its schema. To restore an existing BRON database, first restore its original .env.starter and data folder; the wizard refuses to replace the encryption key or silently lose access to documents.
5. BRON opens at **http://127.0.0.1:9636/webui/**. With no usable model credentials, the provider setup dialog opens automatically.

Later, double-click the same icon. Settings and data are reused; if BRON is already running the browser opens that instance. The main icon runs without a console window. Use **Stop-Local.cmd** after active processing finishes to stop the local app. Closing the browser alone does not stop it.

In the original workstation's outer **BRON** folder, **Start-BRON.vbs**, **Start-BRON.cmd** and **Stop-BRON.cmd** are shortcuts to this same installation. Use those directly. The nested `versions/collections-v3.5` name is historical and does not indicate the running version; it remains the active Git checkout. Older pilot launchers are kept separately in `legacy-launchers`.

## Choose your interface language

Use the **Nederlands / English** selector in the app header. The choice applies immediately and is remembered in this browser. It translates the interface, including setting explanations and processing status; it does not translate documents, source titles, quotations or generated answers. When you change a settings dropdown, the explanation underneath describes the selected option.

## Choose provider, API and model

Select **OpenAI** or **OpenAI-compatible API**, then enter the Chat Completions API base URL, model and personal API key. Native Anthropic and Gemini API formats are not supported; an endpoint must implement the OpenAI-compatible contract.

Configure embeddings separately: endpoint, model and key. Use the same key only when both endpoints are the same. The defaults are `gpt-6-luna` and `text-embedding-3-small`; confirm model access with your provider. Embeddings must return 1536 finite dimensions.

Choose **Testen en opslaan**. BRON makes one short chat request and one embedding request, with a bounded connection check, before saving. These checks can incur a small API charge. Failures remain visible in the dialog so you can correct the settings and retry. Keys are encrypted in PostgreSQL using the installation's encryption key.

Reopen **Instellingen en verbruik** to change settings. Once documents are indexed, the embedding endpoint and model are locked to protect their index compatibility; use a separate installation to change them. In shared hosted mode, the server administrator chooses endpoints/models and users supply their personal credentials.

## Add documents and ask a question

1. Open **Collecties**, choose **Nieuwe collectie** and give your personal collection a recognizable name.
2. Open the collection and choose **Snel / Quick** (regular API) or **Kan wachten / Can wait** (supported OpenAI Batch models, lower API rate). A Batch report can need several 24-hour processing rounds. Select a small text PDF, text document or folder; upload begins immediately in either mode. Cancelling the chooser leaves the collection unchanged.
3. Follow **Verwerking / Processing** until the document is available. Capacity and Batch waits retain real progress. Restarting BRON resumes verified work; an uncertain provider request shows an explicit retry warning because repeating it may cost extra. Retry preserves your selected mode. See [recovery details](INGESTION.md).
4. Open the question area, select the collection/documents and ask: **Wat zijn de belangrijkste bevindingen van dit document? Verwijs naar de bronnen.**
5. Open a cited source and compare the claim with the original passage. Try **Welke beperkingen noemt het onderzoek?** as a follow-up.

Keep the default search settings initially. Automatic OCR and visual chart/table interpretation are not enabled; scanned PDFs may need OCR first. Graph connections help explore sources and do not establish causality. **Tokenverbruik** reports usage; your provider account is authoritative for billing.

## Keep your work

The launcher uses **`.env.starter`** for the database connection and encryption key, and **`var/local-starter/data`** for files. It does not overwrite `.env.local` or the demo. Retain `.env.starter`: recreating it does not restore old credentials. Back up this file, its database and the data folder together. Never share the configuration file or commit it to Git.

For coordinated database/file recovery, follow [Deployment](../DEPLOYMENT.md). The app and PostgreSQL service are separate: stopping BRON does not uninstall or erase the database.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Missing Python, Bun or PostgreSQL | Follow the prerequisite guidance; restart the launcher after installation. |
| PostgreSQL connection refused | Start its service and check the selected host/port. |
| Database password rejected | Correct the entered credentials and retry in the setup page. |
| Provider test fails | Read whether the chat or embedding check failed, then check that service's endpoint, key, model access and quota. Retry after correcting it; failed tests leave saved settings unchanged. |
| Documents are unavailable | Check processing status and any reported upload/indexing error. |
| Port 9636 is occupied by another app | Stop the conflicting app; BRON must not attach to an unrelated server. |
| Setup or server startup fails | Read the browser error and `var/local-starter/install.log` or `server.log`. Remove credentials/document content before sharing logs. |

## Manual development and shared hosting

The manual route uses Python, `requirements.txt`, a configured PostgreSQL database, a stable Fernet encryption key and an explicit `.env.local`, then `python -B run.py`. It defaults to port **9635**. See [Contributing](../CONTRIBUTING.md#local-setup-and-checks). Do not mix this configuration with the icon's `.env.starter`.

For Linux or multi-user hosting, follow [Deployment](../DEPLOYMENT.md) and configure authenticated access. Never publish the local no-login identity through a tunnel. The Docker setup requires a built interface and host-specific verification. Functional validation and its limits are recorded in [Release checks](RELEASE_CHECKS.md).
