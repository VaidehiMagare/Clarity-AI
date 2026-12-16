import "./globals.css";

export const metadata = {
  title: "ClarityAI · Document chat",
  description:
    "Explore sample PDFs and follow answers back to the source page.",
};
export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
