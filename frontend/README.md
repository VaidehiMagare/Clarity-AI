# ClarityAI frontend

This Next.js project runs a UI demo independently of FastAPI. The three sample PDFs are represented by fictional page excerpts. The answers are scripted, and the typing effect simulates streaming. The demo makes no calls to Groq or the ClarityAI API.

## Run in PowerShell

Extract the archive into a new, empty folder outside your existing repository first. Open the resulting frontend folder in VS Code, then open a PowerShell terminal there. The interface was tested with Node.js 24 and npm 11. No Python environment, Docker or API keys are needed.

```powershell
node --version
npm.cmd --version
npm.cmd ci
npm.cmd run dev
```

Open [the local app](http://127.0.0.1:3000) or the address printed by Next.js. Stop with Ctrl+C. To reproduce the production build, stop the dev server, run `npm.cmd run build` and then `npm.cmd start`.

## Present the demo

1. Choose **Summarize the Q3 business review**. Click citation 2 and compare the retention figures against page 9.
2. Switch to dark mode. Close Sources, select **Employee Handbook.pdf** and ask “How much did revenue grow?” That answer is outside the selected document. Switch to **All documents** beneath the input and ask again.
3. Upload a non-sensitive PDF to demonstrate the status changes. The demo checks the filename, MIME type if provided, size, header and a simple end marker. The 10 MB cap is a preview setting. No file is sent, parsed or indexed. The actual backend must independently validate and parse each file.
4. Open a document’s three-dot menu to remove it. This also clears the current chat. Click your profile to reset the demo or sign out and explore the sign-in and registration forms. Use fictional credentials. Authentication is simulated.
5. On a phone, open the menu at the top left to access PDF controls. The panel icon opens Sources.

Reloading restores the three samples and clears chat and uploads. The theme is stored locally when browser storage is available. Nothing is saved to PostgreSQL.

## Where the code lives

| Relative to the frontend folder | Responsibility |
| --- | --- |
| app/layout.jsx | Browser tab title and global stylesheet |
| app/page.jsx | Workspace layout, sidebar, document selection and demo state |
| app/globals.css | Light and dark palettes, layout, phone breakpoints |
| app/fonts/ | Local Inter and Manrope fonts and license text |
| components/Artwork.jsx | Logo, file icon and wave artwork |
| components/Controls.jsx | Theme switch, dialogs, account screens and PDF picker |
| components/Chat.jsx | Input, prompts, chat responses, citation buttons and source panel |
| lib/demo.js | Fictional sample pages, answer matching and local upload checks |
| package.json and package-lock.json | npm scripts and the dependency versions used for this project |
| next.config.mjs | Hides the Next.js development badge in the demo |
| .gitignore | Keeps local builds, installed dependencies and environment files out of Git |

## Connecting the backend later

Keep the UI while replacing the sample answer function and simulated delays with the real endpoints. Use authenticated fetch requests for upload and document status. The chat client will send the JWT via the Authorization header and read the event stream with a ReadableStream. The server will enforce user isolation, produce citations and handle rate limits. Keep provider keys on the server. This preview does not implement those operations.

## Git integration

The archive contains a single frontend folder and no repository metadata. Check for any existing frontend work before adding it to ClarityAI. Use the existing project repository, preserve local changes, and review staged files before committing. Skip node_modules, .next, environment files, the ZIP and the standalone HTML preview.
