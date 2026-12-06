# SmartFlow — Two-Minute Screen-Recording Demo Script

**Target Duration:** ~2 minutes  
**Audience:** Internship interviewers / business operations stakeholders (clear, non-technical language)

---

### [0:00 – 0:20] Introduction & Problem Statement
> "Hi, I'm presenting **SmartFlow**, a spreadsheet workflow automation tool I built in Python and FastAPI. In many operations and finance teams, staff manually review Excel and CSV trackers to find overdue items, missing details, duplicates, or high-value approvals, and then write a status update for management. SmartFlow automates that entire workflow reliably while keeping a human in control."

### [0:20 – 0:45] Uploading & Inspecting Any Spreadsheet
> "Let's upload an actual operations spreadsheet. I can drag and drop an Excel or CSV file right into the workspace. As soon as it uploads, SmartFlow inspects the real file—showing the file format, row and column counts, inferred data types, missing values, and a sample preview. Because different teams name their columns differently, SmartFlow automatically suggests column mappings—like matching 'Payment Due' to Due Date—and lets me review or change any mapping before processing."

### [0:45 – 1:10] Configuring Rules & Running Validation
> "Next, I choose the processing date and configure the business rules—for example, flagging items overdue past today, due within 7 days, missing mandatory fields, duplicate references, amounts above \$10,000, or unrecognised statuses. Notice that if a spreadsheet doesn't have an Amount column, SmartFlow automatically hides that rule as unavailable with a clear explanation. When I click **Run Validation & Exception Engine**, the pipeline tracker updates as each real stage finishes."

### [1:10 – 1:35] Exploring Results & Multi-Exception Records
> "In the dashboard, SmartFlow separates *affected records* from *total exception instances*—so if one invoice is overdue, high-value, and duplicated, it counts as 1 affected record with 3 exception flags. In the Exception Explorer, I can filter by category, severity, or reference ID, open any row to see every reason it was flagged alongside any data-quality issues, and record a human review decision like *Approved* or *Escalated*."

### [1:35 – 2:00] Status Note Review & Exports
> "Finally, SmartFlow generates a concise, professional status note directly from those verified numbers. Optionally, if a Groq API key is configured, it can polish the wording without changing any figures—and if Groq is unavailable, the Python-generated note works completely on its own. I can edit and approve the final note, then download the formatted Excel workbook—with filters, conditional formatting, and a summary sheet—plus the PDF report and approved status note. Thank you!"
