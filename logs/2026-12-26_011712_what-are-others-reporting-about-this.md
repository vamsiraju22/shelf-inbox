# What are others reporting about this, and do they agree?

- Date: 26 December 2026, 01:17
- Model: `gemini-3.5-flash-lite`
- Open article: A-0002, Why Kwality Wall's wants to scoop up Go Zero (Finshots)

## LLM call 1

Sent the system prompt and the full history: 1 messages, 162 characters.

LLM replied:

```json
{"reason": "I need to read the open article to understand the details of the acquisition of Go Zero by Kwality Wall's.", "tool_name": "read_article", "tool_arguments": {"article_id": "A-0002"}}
```

Tool `read_article` returned:

```json
{
  "article_id": "A-0002",
  "source": "Finshots",
  "date": "2026-12-23",
  "title": "Why Kwality Wall's wants to scoop up Go Zero",
  "text": "In today’s Finshots, we explore why an established ice cream brand like Kwality Wall’s decided to acquire a relatively small startup like Go Zero.\n\nBut before we begin, if you’re someone who loves to … [8,115 more characters]",
  "url": "https://finshots.in/archive/why-kwality-walls-wants-to-scoop-up-go-zero/"
}
```

## LLM call 2

Sent the system prompt and the full history: 3 messages, 8,984 characters.

LLM replied:

```json
{"reason": "I need to search the web for reports on the Kwality Wall's acquisition of Go Zero to see what others are reporting and whether they agree.", "tool_name": "search_web", "tool_arguments": {"query": "Kwality Walls Go Zero acquisition stakeholders reports"}}
```

Tool `search_web` returned:

```json
{
  "results": [
    {
      "title": "Kwality Wall’s to Acquire Go Zero for ₹430 Crore: Deal Explained · StockVirtue News",
      "url": "https://stockvirtue.com/news/kwality-walls-go-zero-acquisition-430-crore-2026",
      "date": "Thu, 17 Dec 2026 06:30:00 GMT",
      "extract": "# Kwality Wall’s to Acquire 63.67% Stake in Go Zero for ₹429.75 Crore: What the Deal Means for India's Ice-Cream Market ## What is Go Zero, and why is Kwality W… [340 more characters]"
    },
    {
      "title": "Kwality Wall's Go Zero Acquisition Talks: Majority Stake",
      "url": "https://startupspotlightindia.com/go-zero-acquisition-kwality-walls",
      "date": "Thu, 10 Dec 2026 11:54:45 GMT",
      "extract": "# Kwality Wall’s in Advanced Talks to Acquire Majority Stake in Go Zero Ice Cream The exact stake, potential deal valuation and proposed transaction structure h… [340 more characters]"
    },
    {
      "title": "Kwality Wall’s in Talks to Acquire Majority Stake in Go Zero",
      "url": "https://india.entrepreneur.com/business-news/kwality-walls-in-talks-to-acquire-majority-stake-in-go-zero",
      "date": "Fri, 11 Dec 2026 08:50:57 GMT",
      "extract": "# Kwality Wall’s in Talks to Acquire Majority Stake in Go Zero Go Zero’s investors include DSG Consumer Partners, Saama Capital and V3 Ventures, along with boAt… [340 more characters]"
    },
    {
      "title": "Kwality Wall’s scoops up 63.7% majority stake in Go Zero; Anagram Partners, S&R Associates advise",
      "url": "https://www.barandbench.com/amp/story/law-firms/dealstreet/kwality-walls-scoops-up-637-majority-stake-in-go-zero-anagram-partners-sr-associates-advise",
      "date": "Tue, 22 Dec 2026 12:27:46 GMT",
      "extract": "Kwality Wall’s (India) Limited has acquired a majority stake of 63.7% in SKKY Desserts Private Limited, operator of wellness ice cream brand Go Zero, by way of … [340 more characters]"
    },
    {
      "title": "Kwality Wall's (India) Limited to acquire 63.7% of SKKY Desserts Private Limited (Go Zero), India's leading wellness ice cream brand | Kwality Walls India Limit… [2 more characters]",
      "url": "https://www.kwalitywallsindia.com/news/business-news/kwality-walls-to-acquire-stake-in-go-zero.html",
      "date": "Thu, 17 Dec 2026 10:21:21 GMT",
      "extract": "The acquisition strengthens KWIL’s presence in the fast-growing better-for-you ice cream segment, complementing its portfolio of iconic brands, including Kwalit… [292 more characters]"
    }
  ]
}
```

## LLM call 3

Sent the system prompt and the full history: 5 messages, 13,102 characters.

LLM replied:

```json
{"reason": "I will read one of the web pages to get more details on what others are reporting about the deal structure and agreement.", "tool_name": "read_web_page", "tool_arguments": {"url": "https://stockvirtue.com/news/kwality-walls-aws_acquisition-430-crore-2026"}}
```

Tool `read_web_page` returned:

```json
{
  "error": "Use a url exactly as it appeared in search_web results, an article or the user's question. Call search_web to find one."
}
```

## LLM call 4

Sent the system prompt and the full history: 7 messages, 13,528 characters.

LLM replied:

```json
{"reason": "I will read the correct web page from the search results using the exact URL provided.", "tool_name": "read_web_page", "tool_arguments": {"url": "https://stockvirtue.com/news/kwality-walls-go-zero-acquisition-430-crore-2026"}}
```

Tool `read_web_page` returned:

```json
{
  "url": "https://stockvirtue.com/news/kwality-walls-go-zero-acquisition-430-crore-2026",
  "title": "Kwality Wall’s to Acquire Go Zero for ₹430 Crore: Deal Explained",
  "date": "2026-12-17",
  "text": "Stocks in Focus\nKwality Wall’s to Acquire 63.67% Stake in Go Zero for ₹429.75 Crore: What the Deal Means for India's Ice-Cream Market\nKwality Wall’s will acquire 63.67% of Go Zero for ₹429.75 crore. E… [11,800 more characters]"
}
```

## LLM call 5

Sent the system prompt and the full history: 9 messages, 26,099 characters.

LLM replied:

```json
{"answer": "Other reports from financial and business news outlets—such as [StockVirtue](https://stockvirtue.com/news/kwality-walls-go-zero-acquisition-430-crore-2026), [Bar & Bench](https://www.barandbench.com/amp/story/law-firms/dealstreet/kwality-walls-scoops-up-637-majority-stake-in-go-zero-anagram-partners-sr-associates-advise), and official company announcements—**strongly agree** with the core details reported by Finshots regarding the acquisition:\n\n* **Deal Structure & Valuation:** Outlets report that Kwality Wall's (India) Limited is acquiring a 63.67% (or ~63.7%) majority stake in SKKY Desserts Private Limited (the owner of Go Zero) for ₹429.75 crore, valuing the business at approximately ₹600 crore on a pre-money basis. A second tranche is planned for around Q1 FY31 to acquire the remaining ~36.3% stake.\n* **Financials & Growth:** External reports confirm Go Zero's rapid revenue growth, noting a rise from ₹11.12 crore in FY24 to ₹103.32 crore in FY26, with an expected turnover of ₹200–220 crore for FY27.\n* **Strategic Rationale:** Reports corroborate that the deal provides Kwality Wall's an immediate entry into the faster-growing \"better-for-you\" or wellness ice-cream segment and boosts its presence in quick commerce, while offering Go Zero access to massive offline distribution infrastructure, cold-chain networks, and research expertise.\n\n**What could not be fully checked:** Like Finshots, external news extracts highlight that while revenue growth is impressive, detailed profitability metrics, cash burn rates, and operating margins for Go Zero remain largely undisclosed in public regulatory filings."}
```

## Result

- LLM calls: 5
- Tools used: read_article, search_web, read_web_page, read_web_page

Other reports from financial and business news outlets—such as [StockVirtue](https://stockvirtue.com/news/kwality-walls-go-zero-acquisition-430-crore-2026), [Bar & Bench](https://www.barandbench.com/amp/story/law-firms/dealstreet/kwality-walls-scoops-up-637-majority-stake-in-go-zero-anagram-partners-sr-associates-advise), and official company announcements—**strongly agree** with the core details reported by Finshots regarding the acquisition:

* **Deal Structure & Valuation:** Outlets report that Kwality Wall's (India) Limited is acquiring a 63.67% (or ~63.7%) majority stake in SKKY Desserts Private Limited (the owner of Go Zero) for ₹429.75 crore, valuing the business at approximately ₹600 crore on a pre-money basis. A second tranche is planned for around Q1 FY31 to acquire the remaining ~36.3% stake.
* **Financials & Growth:** External reports confirm Go Zero's rapid revenue growth, noting a rise from ₹11.12 crore in FY24 to ₹103.32 crore in FY26, with an expected turnover of ₹200–220 crore for FY27.
* **Strategic Rationale:** Reports corroborate that the deal provides Kwality Wall's an immediate entry into the faster-growing "better-for-you" or wellness ice-cream segment and boosts its presence in quick commerce, while offering Go Zero access to massive offline distribution infrastructure, cold-chain networks, and research expertise.

**What could not be fully checked:** Like Finshots, external news extracts highlight that while revenue growth is impressive, detailed profitability metrics, cash burn rates, and operating margins for Go Zero remain largely undisclosed in public regulatory filings.
