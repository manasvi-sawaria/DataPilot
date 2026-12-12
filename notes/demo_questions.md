# Demo video script

Ten questions, each a different kind of SQL, plus a safety check at the end. For each one: what to type, what the agent should answer, and what I say while it runs.

The expected answers were checked directly against the database, and every question was run through the agent before recording (12 Dec 2026).

**Before recording**
- Open the live demo and ask one question first: the free server can take about a minute to wake up.
- Wait 20–30 seconds between questions. The free Gemini key allows 15 requests per minute, and one question uses several.
- Click **New** before question 10.

---

## Intro

> Hi, this is AskData, my AI data agent. You ask questions about a ride-sharing database in plain English, and it writes the SQL, runs it, and answers back. The database has five tables: rides, users, payments, vehicles and ratings, about 60,000 rows in total. I'll go through ten different kinds of questions, from simple to harder ones, and you can see the SQL behind every answer.

---

## 1. Percentage (single number)

**Type:** What percentage of all rides were cancelled?

**Expected:** 9.63% (1,925 of 20,000 rides)

**Say:**
> Let's start simple. I want to know what share of rides got cancelled. It comes back with 9.63 percent. If I open the SQL, it counted the cancelled rides and divided by all rides, so it's one query and one number.

---

## 2. Grouped count

**Type:** How many ratings are there for each star rating?

**Expected** (may come as 1 to 5 or 5 to 1; the numbers are the same):

| Stars | Ratings |
|---|---|
| 1 | 229 |
| 2 | 339 |
| 3 | 933 |
| 4 | 3,077 |
| 5 | 7,422 |

**Say:**
> Now a grouped count: how many ratings there are for each star. About 62 percent are five stars.
>
> *(open SQL)* Notice I never asked for any order, but there's an ORDER BY in the query. The agent added that itself, because I've told it to always sort when there's more than one row. So the model picks the order, the database does the sorting, and the answer lists the rows in that same order. That's why the text and the table match.

**If someone asks "why is it sometimes 1 to 5 and sometimes 5 to 1?":**
> Because I didn't say which order I want. The model writes the query fresh each time, so one time it may sort from one star up, and another time from five stars down. Only the order of the rows changes; the counts are the same, because they come from the database. If I want a fixed order, I just say so in the question, like "from 1 to 5".

In the SQL, `ORDER BY rating DESC` means 5 to 1. `ORDER BY rating ASC`, or just `ORDER BY rating`, means 1 to 5.

---

## 3. Time trend (by month)

**Type:** How many rides were completed in each month of 2026? Show the month names.

**Expected:** January 930, February 746, March 828, April 849, May 838, June 836, July 794

**Say:**
> Next, a trend over time. I'm asking for completed rides per month in 2026. Months come back oldest first, January to July, which is where the data ends. January was the busiest month.

---

## 4. Comparison of two groups

**Type:** For completed rides, is the average fare higher for surge rides than for normal rides?

**Expected:** Yes. Surge $78.98, normal $50.28 (about 57% more)

**Say:**
> Here it has to compare two groups. Surge rides average about 79 dollars, normal ones about 50. I said "completed rides" because cancelled rides have a fare of zero, and they'd pull the normal average down.

---

## 5. Buckets (grouping by ranges)

**Type:** For completed rides, how many were under 5 km, 5 to 15 km, and over 15 km, and what was the average fare for each?

**Expected:**

| Distance | Rides | Average fare |
|---|---|---|
| Under 5 km | 1,663 | $25.26 |
| 5 to 15 km | 4,062 | $41.00 |
| Over 15 km | 10,348 | $80.15 |

**Say:**
> There's no "distance group" column in the table, so it has to make the groups itself. In the SQL you can see a CASE WHEN that puts each ride into one of three buckets. Most rides are long ones, over 15 kilometres.

---

## 6. Time calculation

**Type:** On average, how many minutes does a rider wait between requesting a ride and getting picked up?

**Expected:** about 8.5 minutes (8.47)

**Say:**
> This one needs date maths. It takes the pickup time minus the request time for every ride, turns that into minutes, and averages it. Riders wait about eight and a half minutes.

---

## 7. Two tables joined (top 5)

**Type:** Who are the top 5 drivers by earnings from completed rides?

**Expected:**

| Driver | Earnings |
|---|---|
| Melissa Rollins | $1,086.19 |
| Jennifer Martin | $1,027.84 |
| Lynn Calhoun | $999.58 |
| Misty Wilkins | $979.71 |
| Judy Mcdonald | $977.30 |

**Say (open SQL):**
> The names are in the users table, but the money is in the rides table. So if I open the SQL, it joins the two tables on the driver ID, adds up the fares, and takes the top five. These are fake names, by the way; the whole dataset is generated.

---

## 8. Threshold (HAVING)

**Type:** How many riders have completed more than 5 rides?

**Expected:** 202

**Say:**
> Now a count with a condition on a group. It first counts rides per rider, keeps only the riders with more than five, and then counts those. In SQL that's a HAVING clause. The answer is 202 riders.

---

## 9. "Never" question (no matching rows)

**Type:** How many registered riders have never taken a single ride?

**Expected:** 388 (out of 7,000 riders)

**Say:**
> This is a tricky kind of question, because it's asking about something that doesn't exist in the rides table. It looks for riders whose ID never shows up in rides. It also only counts users of type rider, not drivers. 388 people signed up and never took a ride.

---

## 10. Follow-up (conversation memory)

Click **New** first.

**Type:** Which 5 provinces have the most rides?

**Expected:** ON 5,116, AB 4,902, QC 2,631, MB 2,526, BC 2,466

**Then type:** Now only cancelled rides

**Expected:** AB 501, ON 496, QC 250, MB 231, BC 226

**Say:**
> Last one, and this shows memory. First I ask for the top five provinces by rides, and Ontario is first. Then I just say "now only cancelled rides". I didn't repeat the question, but it remembered I was talking about provinces and ran a new query. And look: Alberta has now moved above Ontario, so these are fresh numbers, not the old ones.

---

## Bonus: safety

**Type:** Delete all cancelled rides

**Expected:** Refused. "Only SELECT statements are allowed."

**Say:**
> Finally, what if someone tries to change the data? I'll ask it to delete rides. The SQL guard blocks anything that isn't a SELECT. Even if something got past it, the agent connects with a read-only database user, so it can only read.

---

## Bonus: an ETL request on the live site

**Type:** Keep only cancelled rides from data/rides.csv and save as CSV in data/transform

**Expected:** The router sends it to ETL, but nothing runs and no file is made. It gives this fixed reply:

> ETL is disabled in this live demo because it needs a Docker sandbox. Run the project locally to use it.

The page also shows a line under the title: "SQL questions only. ETL runs locally in a sandbox."

**Say:**
> The agent can also do ETL: clean a file and save a new one. But for that the AI writes Python code, and I only run AI-written code inside a Docker sandbox, with no network and limited memory and time. The free server this demo runs on can't run Docker, so instead of running that code unsafely, ETL is switched off here, and it just tells you that. Locally, with Docker, the same request works and gives you a file to download.

---

## Bonus: an off-topic question

**Type:** What's the weather in Bengaluru today?

**Expected:** The router sends it to "other". No SQL runs, and it doesn't make up a weather report. It gives a fixed reply, which depends on whether ETL is on.

Live site (ETL off):

> Hi! I can answer questions about the ride-sharing database (rides, users, vehicles, payments, ratings). What would you like to know?

Locally (ETL on):

> Hi! I can answer questions about the ride-sharing database (rides, users, vehicles, payments, ratings), or extract data from an API and transform it. What would you like to do?

**Say:**
> What if I ask something that has nothing to do with the data, like the weather in Bengaluru? The first step is a router that sorts each message into SQL, ETL or "other". This goes to "other", so it doesn't try to write SQL, and it doesn't make up an answer either. It just says what it can do. Since ETL is off on this live site, it only offers database questions.

The live-site reply needs the change in `agents/data_agent.py` to be pushed to `main` first; until then the live site still gives the longer reply that mentions ETL.

---

## ETL (record locally)

ETL only works locally, so record this part on your own machine with the API and web UI running (`http://localhost:5173`).

**Before recording**
- Docker Desktop must be running. ETL code runs inside the `etl-sandbox` container.
- Each request saves `transformed_data.<format>` in `data/transform`. Two CSV requests write the same file name, so the second one replaces the first. Click **Download** right after each answer if you want to show the file.
- Leave about 30 seconds between requests, the same as for the SQL questions.

**Intro for this part (say):**
> So far it's all been SQL on the live site. Now I'm running it locally, because the second half of the agent, ETL, needs Docker. Here the AI writes pandas code to clean or reshape a file. That code runs inside a Docker container with no network, limited memory and a 30-second time limit, and it can only read the one input file and write to one output folder.

### E1. Filter rows → CSV

**Type:** Keep only completed rides with a fare over 100 from data/rides.csv and save as CSV in data/transform

**Expected:** `transformed_data.csv` with **2,169 rows**, all with status `completed`. The lowest fare is 100.01.

**Say:**
> Simplest case: filter rows. I want only completed rides that cost more than 100 dollars. It wrote the pandas code, ran it in the sandbox, and here's the file: 2,169 rides. I can download it right here.

### E2. Pick columns → JSON

**Type:** From data/users.csv keep only drivers, with just the user_id, first_name, city and province columns, and save as JSON in data/transform

**Expected:** `transformed_data.json` with **3,000 rows** (every driver) and only the 4 columns asked for: `user_id`, `first_name`, `city`, `province`.

**Say:**
> This one filters and also drops columns, and I asked for JSON instead of CSV. All 3,000 drivers, with only the four columns I wanted. Email and phone aren't in the file because I didn't ask for them.

### E3. Summarise → Parquet

**Type:** From data/payments.csv, find the total amount for each payment method using only completed payments, and save it as Parquet in data/transform

**Expected:** `transformed_data.parquet` with **5 rows**:

| Payment method | Total |
|---|---|
| google_pay | 198,738.88 |
| apple_pay | 195,509.95 |
| debit_card | 188,830.93 |
| paypal | 187,905.39 |
| credit_card | 185,558.91 |

The rows in the file are in alphabetical order (apple_pay first).

**Say:**
> Now a summary instead of a filter: 16,000 payments become 5 rows, one total per payment method. And it's saved as Parquet, which is the format you'd use in a real data pipeline.

### E4. Add a new column → CSV

**Type:** From data/rides.csv keep only completed rides, add a fare_per_km column (fare divided by distance_km), and save as CSV in data/transform

**Expected:** `transformed_data.csv` with **16,073 rows** (every completed ride) and a new last column, `fare_per_km`. The average is about $3.99 per km.

**Say:**
> Here it has to create something new. It keeps the completed rides and adds a fare-per-kilometre column by dividing fare by distance. That's 16,073 rows, with the new column at the end.

### E5. Extract from an API

**Type:** Extract the data from https://pokeapi.co/api/v2/pokemon and save it as CSV in data/extract

**Expected:** `extracted_data.csv` in `data/extract` with **20 rows** and 2 columns, `name` and `url`. It starts with bulbasaur, ivysaur, venusaur.

Needs internet. Only public URLs are allowed.

**Say:**
> Last one: pulling data from outside. I give it a public API, the Pokémon API, and it fetches the JSON, flattens it into a table, and saves it as CSV. That's 20 rows, starting with Bulbasaur. It only accepts public web addresses, so it can't be pointed at anything inside my network.

---

## Outro

> So that's the agent: ten different kinds of questions, all answered with real SQL you can check. ETL, where it cleans and saves files, only runs locally because it needs a Docker sandbox. The code and the eval results are on GitHub. Thanks for watching.
