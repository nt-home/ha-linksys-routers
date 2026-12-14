# Release and Versioning Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to every version bump and release-related change.

## Release Control

- Claude MUST NOT push, tag or create or promote a release unless the user asks for it.
- A published version MUST NOT be rewritten and a failed release MUST be deleted and rebuilt from a fixed commit.
- A release MUST first publish as a pre-release with the zip and sbom.cdx.json and stay a pre-release for 7 days.

## Versioning

- The manifest version, the release tag without a v and the first versioned changelog heading MUST be identical.
- Version numbers MUST follow Semantic Versioning with major for breaking changes, minor for compatible features and patch for compatible fixes.
- Release notes MUST state user-visible changes, security fixes, the minimum Home Assistant version, the support period and the deletion behaviour.

## Rollback

- A failed migration MUST leave the previous version installable and rollback MUST be a reinstall of the previous tag.

## Enforcement

- The release workflow check of tag against manifest version enforces this file, and it only explains the intent.

## Sources

- technical.implementation.instructions.md
- technical.requirements.instructions.md
