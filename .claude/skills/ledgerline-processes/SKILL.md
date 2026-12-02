---
name: ledgerline-processes
description: Look up Ledgerline company business processes (the 31 jobs described in ledgerline-data-room/docs/processes.md) by ID, name, keyword, owner role, department or system. Use when the user asks how something is done at Ledgerline, who owns a process, what a process's steps, volume, time cost, pain points or related files are, or wants to pick, combine or compare processes for automation or improvement.
---

# Ledgerline business processes

The source of truth is `ledgerline-data-room/docs/processes.md`, relative to the project root `/home/node/AI-project`. Always read it fresh with the Read tool. Do not rely on a copy in memory, because the file may have changed.

## What the file contains

- 31 processes in six departments: Finance (FIN-1 to FIN-7), Sales (SAL-1 to SAL-6), Marketing (MKT-1 to MKT-5), Customer Success (CS-1 to CS-5), Support (SUP-1 to SUP-5), and Operations (OPS-1 to OPS-3).
- Each process has: Owner, How often, Volume, Time spent (the people who do the work estimated this, so treat it as a self-estimate), Systems, Steps today, Where it hurts, and Related files.
- Related file paths are relative to `ledgerline-data-room/`. Give them in that form, or with the full prefix if the user will open them from elsewhere.

## How to answer

1. **Read the file** with the Read tool. Use `offset` and `limit` only if the file is too long to read in one go.
2. **Match the request** to one or more processes:
   - An ID such as `FIN-1` or `cs-3` maps to that process, case-insensitively.
   - A keyword such as "collections", "renewal", "forecast" or "Zendesk" matches the process name, steps, systems or pain points. Show every match, and say which field matched when the match is not obvious.
   - An owner role such as "AR Specialist" or "Head of Sales" returns all processes that role owns.
   - A department returns that department's processes.
   - A request for everything, or for a list, returns a table: ID, name, owner, frequency, weekly hours.
3. **Present the result** in this shape for each process you return:
   - Header: `ID: Name`
   - Owner, frequency, volume, time spent, systems (one line each, or a single line of key facts)
   - Steps today, numbered as written in the file
   - Where it hurts, quoted or closely paraphrased
   - Related files, as paths
4. **For combining or comparing processes**, list the processes side by side and point out the overlaps. Overlaps include shared systems, shared related files, and pain points that depend on another process. The file says you may combine processes or propose something not on the list. If you propose something new, label it clearly as a proposal and keep it separate from the file's content.
5. **If nothing matches**, say so. List the closest IDs, and do not invent a process.

## Rules

- Quote the file's facts. Do not add steps, volumes or hours that the file does not contain.
- Mark time figures as the team's own estimates.
- If the user asks about something the file does not cover, say it is not in `processes.md`. Check `ledgerline-data-room/docs/process_maps.md` only if the user asks for diagrams or flows, and say which file the information came from.
- Keep answers short by default. Return the full detail only for the process or processes the user actually asked about.
