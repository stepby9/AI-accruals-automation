# Debugging AI Analysis Issues

This document explains how to investigate cases where the AI's analysis doesn't match the data in Snowflake.

## Common Issue: AI Says Field is NULL but Database Shows Value

**Example**: AI says "calendar_period null" but when you query Snowflake, CALENDAR_PERIOD has a value.

### Possible Causes

1. **AI Hallucination** - The AI incorrectly interprets or describes the data
2. **Data Actually is NULL** - The specific bill line the AI is referring to actually has NULL in Snowflake
3. **Multiple Bills Confusion** - The PO has multiple bills, and the AI is referring to a different bill than you're checking
4. **Data Transmission Error** - The data wasn't correctly serialized/sent to the AI (rare)

## Debugging Tools

### 1. Check Bill Data Directly in Snowflake

Check what's actually stored in the database for a specific bill:

```bash
python check_bill_in_snowflake.py PSK25100316
python check_bill_in_snowflake.py PSK25100316 --po PO123456
```

**What it does**:
- Queries `ACCRUALS_AUTOMATION_RELATED_BILLS_FOR_ANALYSIS_INPUT` view directly
- Shows all columns for the bill
- Highlights CALENDAR_PERIOD and POSTING_PERIOD values
- Warns if CALENDAR_PERIOD is NULL

**When to use**: When you want to verify what's actually in the Snowflake view.

### 2. Debug PO Data Sent to AI

See the exact JSON that gets sent to the AI for a specific PO:

```bash
python debug_po_data.py PO123456
```

**What it does**:
- Loads PO line data from Snowflake
- Loads all related bills
- Serializes the data exactly as the accrual engine does
- Prints the full JSON that would be sent to AI
- Highlights CALENDAR_PERIOD for each bill
- Saves JSON to `debug_output/po_data_PO123456_timestamp.json`

**When to use**: When you want to verify the AI is receiving correct data.

### 3. Test Single PO Analysis

Run AI analysis on a specific PO without "already processed" checks:

```bash
python test_single_po_analysis.py PO123456
python test_single_po_analysis.py PO123456 --month "October 2025"
```

**What it does**:
- Runs full AI analysis on one PO
- Shows detailed results including reasoning
- Saves to timestamped test CSV
- Does NOT upload to Snowflake

**When to use**: When testing prompt changes or investigating specific analysis issues.

## Investigation Workflow

When the AI's analysis doesn't match what you expect:

### Step 1: Verify Snowflake Data

```bash
# Check the specific bill mentioned in the AI's reasoning
python check_bill_in_snowflake.py PSK25100316
```

**Look for**:
- Is CALENDAR_PERIOD actually NULL in Snowflake?
- Are there multiple rows for this bill?
- What's the POSTING_PERIOD value?

### Step 2: Check Data Sent to AI

```bash
# Debug the full PO data
python debug_po_data.py PO123456
```

**Look for**:
- How many related bills are there?
- Does each bill have the correct CALENDAR_PERIOD value in the JSON?
- Is the data correctly serialized?

### Step 3: Compare and Identify Issue

Compare the outputs from Step 1 and Step 2:

| Scenario | Snowflake | JSON to AI | Diagnosis |
|----------|-----------|------------|-----------|
| A | CALENDAR_PERIOD = "Oct 2025" | CALENDAR_PERIOD: "Oct 2025" | ✅ Data is correct → AI hallucination |
| B | CALENDAR_PERIOD = NULL | CALENDAR_PERIOD: null | ✅ AI is correct → Bill not posted yet |
| C | CALENDAR_PERIOD = "Oct 2025" | CALENDAR_PERIOD: null | ❌ Data transmission issue |
| D | Multiple bills, some NULL | Multiple bills shown | 🔍 Check which bill AI is referring to |

### Step 4: Take Action

**If AI Hallucination (Scenario A)**:
- This is expected behavior - LLMs sometimes misinterpret data
- Consider improving the prompt in `prompts/accrual_analysis.yaml`
- Add more explicit instructions about checking CALENDAR_PERIOD
- May need to adjust temperature or add examples

**If Data Actually NULL (Scenario B)**:
- AI is correct! The bill hasn't been posted to a calendar period yet
- This is a valid finding
- No action needed

**If Data Transmission Issue (Scenario C)**:
- Very rare - serialization bug
- Check `src/processors/accrual_engine.py:167-174` (serialize_value function)
- File a bug report

**If Multiple Bills (Scenario D)**:
- Look at all bills in the debug output
- Identify which bill the AI is referring to in its reasoning
- That specific bill might have NULL even if others don't

## Example Investigation

**Issue**: AI says "calendar_period null" for bill PSK25100316, but you checked Snowflake and it shows "Oct 2025"

**Investigation**:

```bash
# Step 1: Check Snowflake
python check_bill_in_snowflake.py PSK25100316 --po PO123456
```

Output shows:
```
Row 1 of 2
  BILL_NUMBER: PSK25100316
  POSTING_PERIOD: Oct 2025
  CALENDAR_PERIOD: ❌ NULL

Row 2 of 2
  BILL_NUMBER: PSK25100316
  POSTING_PERIOD: Oct 2025
  CALENDAR_PERIOD: ✓ Oct 2025
```

**Finding**: The bill has **2 rows** in the view (multiple line items). One has NULL CALENDAR_PERIOD, one has "Oct 2025".

**Conclusion**: The AI was correctly identifying that **one of the lines** has NULL CALENDAR_PERIOD! You were checking a different query that might have aggregated the data or only shown one row.

## Preventing False Positives

### Check Row Count

When querying Snowflake manually, always check:
- How many rows exist for that bill number?
- Are you looking at bill-level data or line-level data?
- Does the view join multiple tables that create multiple rows?

### Use the Debug Tools

Don't query Snowflake manually - use the debug tools which query the exact same view the code uses:
- `check_bill_in_snowflake.py` - Shows ALL rows from the view
- `debug_po_data.py` - Shows exactly what the AI receives

### Review AI Reasoning Carefully

The AI often provides specific details:
- "PSK25100316 line 1 has calendar_period null"
- "PSK25100316 not posted (calendar_period null)"
- "PSK25100316 posted to Oct 2025"

Pay attention to whether it mentions specific lines or aggregated data.

## When to Update Prompts

If you consistently see AI misinterpretations (hallucinations), consider:

1. **Add explicit instructions** in `prompts/accrual_analysis.yaml`:
   ```yaml
   - When checking if a bill is posted, look at the CALENDAR_PERIOD field
   - If CALENDAR_PERIOD is null or empty, the bill is NOT posted
   - If CALENDAR_PERIOD has a value (e.g., "Oct 2025"), the bill IS posted
   ```

2. **Add examples** of correct reasoning:
   ```yaml
   examples:
     - bill: PSK123
       calendar_period: "Oct 2025"
       conclusion: "Bill PSK123 is posted to Oct 2025"
     - bill: PSK456
       calendar_period: null
       conclusion: "Bill PSK456 is not yet posted (calendar_period null)"
   ```

3. **Lower temperature** for more deterministic responses:
   ```yaml
   temperature: 0.1  # More conservative, less creative
   ```

## Related Files

- [src/processors/accrual_engine.py](src/processors/accrual_engine.py) - Serializes data and sends to AI
- [src/clients/snowflake_data_client.py](src/clients/snowflake_data_client.py#L1002-1022) - Query that fetches bill data
- [prompts/accrual_analysis.yaml](prompts/accrual_analysis.yaml) - AI prompt configuration
- [test_single_po_analysis.py](test_single_po_analysis.py) - Test single PO analysis