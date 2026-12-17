import { expect, test } from "@playwright/test";

test("full-stack workflow: demo hydration, upload, RAG chat + citations, graph, monitor, and providers", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Agentic Document Intelligence" })).toBeVisible();
  await expect(page.getByText("Backend Online")).toBeVisible();

  // 1. Hydrate synthetic ApexNova demo
  await page.getByRole("button", { name: "Load ApexNova Demo" }).click();
  await expect(page.getByText("Knowledge Graph (7)")).toBeVisible();

  // 2. Document upload, duplicate check, and deletion
  await page.getByRole("button", { name: /Documents \(/ }).click();
  const fileInput = page.getByTestId("document-file-input");
  await fileInput.setInputFiles({
    name: "e2e_brief.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("ApexNova NovaVector handles semantic retrieval for Core Cloud with 99.9% uptime."),
  });
  await expect(page.getByText(/Indexed 'e2e_brief.txt'/)).toBeVisible();
  await expect(page.getByText("e2e_brief.txt").first()).toBeVisible();

  // Duplicate upload check
  await fileInput.setInputFiles({
    name: "e2e_brief_dup.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("ApexNova NovaVector handles semantic retrieval for Core Cloud with 99.9% uptime."),
  });
  await expect(page.getByText(/Duplicate detected:/)).toBeVisible();

  // Delete uploaded document
  await page.getByRole("button", { name: "Delete" }).first().click();
  await expect(page.getByText(/Deleted document/)).toBeVisible();

  // 3. RAG Chat with SSE streaming & citations
  await page.getByRole("button", { name: /AI Chat & Citations/ }).click();
  const chatInput = page.getByLabel("Chat query input");
  await chatInput.fill("What was Core Cloud FY2026 revenue and what product does it provide?");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByRole("button", { name: "[Evidence 1]" }).first()).toBeVisible();
  await page.getByRole("button", { name: "[Evidence 1]" }).first().click();
  await expect(page.getByText("Selected [Evidence 1]")).toBeVisible();

  // 4. Knowledge Graph tab
  await page.getByRole("button", { name: /Knowledge Graph/ }).click();
  await expect(page.getByText(/Interactive Knowledge Graph \(7 nodes, 6 edges\)/)).toBeVisible();
  await expect(page.locator(".react-flow__node").first()).toBeVisible();

  // 5. Activity Monitor & Jobs tab
  await page.getByRole("button", { name: /Activity & Jobs/ }).click();
  await expect(page.getByText("Agent Activity Monitor (Live SSE)")).toBeVisible();
  await expect(page.getByText(/Processing completed/).first()).toBeVisible();

  // 6. Provider Settings tab
  await page.getByRole("button", { name: "Providers" }).click();
  await expect(page.getByText("Provider Configuration (Ollama, Groq, OpenAI)")).toBeVisible();
  await expect(page.getByText("Environment & Connectivity Preflight")).toBeVisible();
  await page.getByRole("button", { name: "Apply Provider Settings" }).click();
  await expect(page.getByText("Provider settings updated.")).toBeVisible();
});
