// Only these fictional excerpts can produce answers. Replace this module
// with an API adapter when the document and chat routes are available.

//  SAMPLE DOCUMENTS & RESPONSES

export const samples = [
  {
    id: "review",
    name: "Q3 Business Review.pdf",
    pages: 18,
    sections: [
      {
        page: 4,
        title: "Revenue growth",
        quote:
          "Revenue reached $2.4 million in Q3, up 18% from Q2. Renewals from enterprise customers accounted for most of the increase.",
        answer:
          "Q3 revenue rose 18% to $2.4 million, largely because enterprise customers renewed their contracts.",
      },
      {
        page: 9,
        title: "Customer retention",
        quote:
          "The team retained 94% of customers in Q3, compared with 89% in Q2. The new onboarding program cut time to first use from five days to three.",
        answer:
          "Customer retention improved from 89% to 94%. Customers also started using the product two days sooner.",
      },
      {
        page: 12,
        title: "Original pilot plan",
        quote: "The Q3 plan calls for a pilot with five enterprise customers.",
        answer: "The original Q3 plan proposed five enterprise customers for the pilot.",
      },
    ],
    prompts: [
      "Summarize the Q3 business review",
      "How much did revenue grow?",
      "What changed in customer retention?",
    ],
  },
  {
    id: "roadmap",
    name: "Product Roadmap.pdf",
    pages: 12,
    sections: [
      {
        page: 3,
        title: "October release",
        quote:
          "The October release will introduce shared workspaces and team permissions. A pilot with ten enterprise customers starts in the first week.",
        answer:
          "Shared workspaces and team permissions are scheduled for October, starting with a ten-customer pilot.",
      },
      {
        page: 7,
        title: "November release",
        quote:
          "In November, customers will be able to export a report as a PDF and schedule weekly email summaries. Both features depend on the reporting service upgrade.",
        answer:
          "PDF exports and scheduled email summaries are planned for November, pending a reporting service upgrade.",
      },
    ],
    prompts: [
      "Which features launch next quarter?",
      "What is planned for October?",
      "What depends on the reporting upgrade?",
    ],
  },
  {
    id: "handbook",
    name: "Employee Handbook.pdf",
    pages: 32,
    sections: [
      {
        page: 14,
        title: "Annual leave",
        quote:
          "Full-time employees receive 24 days of paid annual leave each calendar year. Up to five unused days may be carried forward into the following year.",
        answer:
          "Full-time employees receive 24 days of paid annual leave. They can carry over up to five unused days into the next year.",
      },
      {
        page: 15,
        title: "Requesting time off",
        quote:
          "Submit planned leave through the employee portal at least five working days in advance. Your reporting manager approves the request.",
        answer:
          "Submit your request in the employee portal at least five working days in advance for your manager to approve.",
      },
    ],
    prompts: [
      "What is the annual leave policy?",
      "How many days can I carry over?",
      "How do I request time off?",
    ],
  },
].map((doc) => ({ ...doc, status: "PROCESSED" }));

export function answerQuestion(question, documents) {
  const q = question.trim().toLowerCase();
  const result = [];
  // A scripted two-document example for the demo, independent of real uploads.
  if (/pilot/.test(q) && /chang|compar|original|previous|old/.test(q)) {
    const review = documents.find((doc) => doc.id === "review");
    const roadmap = documents.find((doc) => doc.id === "roadmap");
    if (!review || !roadmap) {
      return { text: "I don’t know. Select All documents with both the Q3 review and roadmap available.", sources: [] };
    }
    return {
      text: "The Q3 plan proposed five enterprise customers.\n\nThe October roadmap increased the pilot to ten, doubling the planned group.",
      sources: [
        { ...review.sections[2], name: review.name, id: review.id },
        { ...roadmap.sections[0], name: roadmap.name, id: roadmap.id },
      ],
    };
  }
  const summary = /summari[zs]e|summary|overview|key takeaways|highlights/.test(
    q,
  );
  const all =
    summary &&
    (/all documents|all files|all three/.test(q) ||
      (documents.length === 1 &&
        /^(summari[zs]e|summary|overview|key takeaways|highlights)( (this|the|my|selected))?( (document|pdf|file))?[.!?]*$/.test(
          q,
        )));
  for (const doc of documents) {
    if (!doc.sections) continue;
    let chosen = [];
    const [first, second] = doc.sections;
    if (all) chosen = doc.sections;
    else if (doc.id === "review") {
      if (/revenue|renewal|sales/.test(q)) chosen = [first];
      else if (/retention|onboarding/.test(q)) chosen = [second];
      else if (
        /\bq3\b|business review/.test(q) &&
        (summary || /perform|results/.test(q))
      )
        chosen = doc.sections;
    } else if (doc.id === "roadmap") {
      if (/october|pilot|permission/.test(q)) chosen = [first];
      else if (/november|reporting upgrade|export/.test(q)) chosen = [second];
      else if (/roadmap|next quarter|feature|release/.test(q))
        chosen = doc.sections;
    } else if (doc.id === "handbook") {
      if (/request|apply|approve/.test(q) && /leave|time off/.test(q))
        chosen = [second];
      else if (/carry|paid days|how many.*leave/.test(q)) chosen = [first];
      else if (/annual leave|leave policy|handbook|vacation|time off/.test(q))
        chosen = doc.sections;
    }
    for (const part of chosen)
      result.push({ ...part, name: doc.name, id: doc.id });
  }
  if (!result.length) {
    const localOnly = documents.every((doc) => !doc.sections);
    return {
      text: localOnly
        ? "I don’t know. This preview checks uploads locally but only answers questions about the three sample PDFs."
        : "I don’t know. I couldn’t find that in the selected sample pages.",
      sources: [],
    };
  }
  return { text: result.map((c) => c.answer).join("\n\n"), sources: result };
}

export async function checkFile(file) {
  if (
    !/\.pdf$/i.test(file.name) ||
    (file.type && file.type !== "application/pdf")
  )
    return "Choose a PDF file.";
  if (file.size > 10 * 1024 * 1024)
    return "This file exceeds the 10 MB demo limit.";
  if ((await file.slice(0, 5).text()) !== "%PDF-")
    return "The file has no PDF header. Try another PDF.";
  return "";
}
