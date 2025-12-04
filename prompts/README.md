# AI Prompts Directory

This directory contains AI prompts used by the Finance Accruals Automation system. Prompts are stored as YAML files for easy editing and version control.

## Available Prompts

### `accrual_analysis.yaml`
- **Purpose**: Analyzes PO lines to determine monthly accrual needs
- **AI Model**: GPT-4o
- **Used by**: `AccrualEngine` class (`src/processors/accrual_engine.py`)
- **Key Features**:
  - Business rules enforcement (pre-filtered data from Snowflake)
  - Currency-aware calculations
  - Monthly accrual estimation
  - Confidence scoring

### `invoice_extraction.yaml`
- **Purpose**: Extracts structured data from invoice documents
- **AI Model**: GPT-4o Vision
- **Used by**: `InvoiceProcessor` class (`src/processors/invoice_processor.py`)
- **Key Features**:
  - Multi-format support (PDF, Excel, Word, Images)
  - Foreign language detection and translation
  - Service period detection
  - Line items extraction

## YAML File Structure

```yaml
system_prompt: |
  System-level instructions for the AI...

user_prompt_template: |
  User prompt with template variables like {variable_name}...

# Model configuration
model: "gpt-4o"
temperature: 0.1  # Optional - only for models that support it
response_format: "json_object"  # Optional
```

## Template Variables

Prompts can use template variables (e.g., `{current_date}`) that get replaced at runtime:

- **accrual_analysis.yaml variables:**
  - `current_date`, `current_month`
  - `po_id`, `line_id`, `vendor_name`, `gl_account`
  - `amount`, `amount_usd`, `remaining_balance`, `remaining_balance_usd`
  - `currency`, `delivery_date`, `prepaid_start_date`, `prepaid_end_date`
  - `bills_section`, `invoices_section`

- **invoice_extraction.yaml variables:**
  - `content_section` (for text or image content)

## Editing Prompts

### Safe Editing Guidelines

1. **Always validate YAML syntax** before saving
2. **Test template variables** - ensure all `{variables}` are provided by the code
3. **Keep JSON response format consistent** - don't change field names without updating code
4. **Preserve the overall structure** - system_prompt, user_prompt_template, model config

### Business Rule Changes

To modify accrual business rules:

1. Edit `accrual_analysis.yaml`
2. Modify the `BUSINESS RULES` or `ANALYSIS INSTRUCTIONS` sections
3. Test with a small batch before production use

### Model Configuration

Change AI behavior by adjusting:
- `model`: Which OpenAI model to use (e.g., "gpt-4o", "gpt-4o-mini")
- `temperature`: Creativity level (0.0 = deterministic, 1.0 = creative) - Optional, not all models support this
- `response_format`: Output format (e.g., "json_object") - Optional

## Version Control

- Track prompt changes in git commit messages
- Test changes with small batches before production use
- Changes take effect immediately (no code restart needed)

## Testing Prompts

Use the prompt manager to test prompts:

```python
from src.utils.prompt_manager import PromptManager

pm = PromptManager()

# Get system prompt
system = pm.get_system_prompt("accrual_analysis")

# Get user prompt with template variables
user = pm.get_user_prompt("accrual_analysis",
    current_date="2024-01-15",
    po_number="PO123",
    amount="10000.00",
    # ... other variables
)

# Get model configuration
config = pm.get_model_config("accrual_analysis")
print(f"Model: {config['model']}")
```

## Troubleshooting

### Common Issues

1. **YAML Syntax Errors**: Use a YAML validator (https://www.yamllint.com/)
2. **Missing Template Variables**: Error will show which variables are missing
3. **Model Errors**: Verify model names at https://platform.openai.com/docs/models
4. **Temperature not working**: Some models (like o1-preview) don't support temperature parameter

### Reloading Prompts

Prompts are loaded fresh each time the processor is initialized. To test changes:

```bash
# Just re-run the script
python run_accrual_analysis.py
python run_invoice_extraction.py
```

No code restart or cache clearing needed!

## Best Practices

1. **Keep prompts focused** - Each prompt should have a single, clear purpose
2. **Use descriptive variable names** - `{current_date}` not `{date}`
3. **Include examples** in prompts when helpful
4. **Test thoroughly** after changes
5. **Document significant changes** in git commits