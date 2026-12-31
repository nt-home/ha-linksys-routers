---
paths:
  - "custom_components/*/strings.json"
  - "custom_components/*/translations/**/*.json"
  - "custom_components/*/icons.json"
  - "README.md"
  - "CHANGELOG.md"
  - "SECURITY.md"
  - "docs/**/*.md"
---

# Localization and Documentation Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to user-facing text and to repository documents.

## User-Facing Text

- All user-facing text MUST come from strings.json and translations/en.json, and en.json MUST equal strings.json with every reference written out.
- Every error, exception, issue and entity key raised in code MUST have text, with no URLs, HTML or key references in values.
- Every config and options field MUST have a data_description in strings.json.

## Repository Documents

- README.md, CHANGELOG.md, quality_scale.yaml and every affected document MUST be updated in the same change that invalidates them.
- README.md MUST cover connection, installation, every config and options field, update frequency, limitations, removal and the security and privacy statement.
- CHANGELOG.md MUST follow Keep a Changelog 1.1.0 and version numbers MUST follow Semantic Versioning 2.0.0.
- SECURITY.md MUST hold a private reporting path, the 7, 30 and 90 day fix timelines and the exceptions table.

## Style

- Documents SHOULD be neutral and factual, in present tense, with one idea per sentence.
- Layer, module, rule and class names in documents MUST match the requirements documents exactly.
- Normative keywords in documents MUST be uppercase and follow BCP 14.

## Enforcement

- The test test_strings_json_mirrors_translations and the hassfest job enforce this file, and it only explains the intent.

## Sources

- technical.implementation.instructions.md
- coding.instructions.md
