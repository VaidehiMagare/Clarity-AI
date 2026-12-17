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


## Try the shared library

1. With **All documents** selected, ask “How did the pilot change?” Open Sources to compare the Q3 review on page 12 with the updated roadmap on page 3.
2. Open Files and add a non-sensitive PDF up to 10 MB. Create a new chat in the sidebar. The conversation starts empty and Files still shows the upload.
3. Add another PDF with the same name. Upload numbers identify the order added. Select a file to open the original or remove it from all chats.
4. Use the three dots next to a chat to rename or delete it. Deleting a chat preserves all files. Try the theme toggle and search box.

## Demo limits

Only the three fictional samples support answers. The PDF checks and progress indicators simulate ingestion. Uploads stay in browser memory. Refreshing, resetting the demo or signing out clears uploads and conversations. Authentication is simulated. Use fictional credentials. Only the theme preference is saved locally.

## Code map

- app/page.jsx manages chat state and the shared PDF library.
- components/Chat.jsx renders the question box, conversation and citations.
- components/Controls.jsx contains upload, theme and account controls.
- components/Artwork.jsx contains the logo and illustrations.
- lib/demo.js contains the sample answers and local upload checks.
- app/globals.css styles the desktop and mobile layouts.

## Choose references for each chat

Click All documents below the question box. Clear the selection, tick any combination of ready PDFs and click Done. The checkboxes in Files control the same selection. Changes apply immediately. An empty selection pauses sending. Removing a file drops it from every selection without adding alternatives.

All documents automatically includes future ready uploads. Individual checkboxes create a fixed list, even if you tick every current PDF. Start a new chat for an independent selection. To try the scripted comparison, tick only Q3 Business Review.pdf and Product Roadmap.pdf and ask “How did the pilot change?”
