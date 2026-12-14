# Git, Commit, and Pull Request Management Guide

## Overview

Clear, consistent Git workflows and communication practices form the foundation of effective software development collaboration. This document establishes normative standards for managing commits, pull requests, and naming conventions across the project lifecycle, ensuring that project history remains legible, searchable, and actionable for all team members and automated systems.

The guidance presented here aligns with [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/), [Microsoft's Engineering Playbook](https://github.com/microsoft/code-with-engineering-playbook/blob/main/docs/code-reviews/pull-requests.md), and consensus industry standards established across leading open-source projects and enterprise development organizations. Adherence to these conventions enables automated tooling for changelog generation, semantic versioning, and continuous integration workflows.

## Commit Message Standards

Commit messages serve as the permanent record of why changes were made. A well-written commit message enables future team members—including future versions of yourself—to understand the rationale, scope, and impact of a change without requiring contextual investigation or code archaeology.

### Structural Components of Commit Messages

Every commit message consists of at most four structural elements arranged in a specific sequence. The commit subject line functions as the primary summary and must appear first, followed by an optional blank line and message body, concluding with optional footers for metadata and issue references.

The atomic structure follows this pattern:

```
<type>[optional scope]: <description>

[optional body]

[optional footer(s)]
```

The type element appears first and serves as a categorical classifier that communicates the nature of the change to both human readers and automated systems. Permitted types include `feat` for new feature additions, `fix` for bug corrections, `refactor` for structural code improvements without behavioral changes, `docs` for documentation-only modifications, `style` for formatting corrections that do not alter functionality, `test` for test additions or modifications, `chore` for maintenance tasks and dependency updates, `perf` for performance optimizations, and `ci` for continuous integration configuration changes. The scope element, enclosed in parentheses and immediately following the type, provides optional contextual information about which component or subsystem the change affects. The description then follows immediately after a colon and single space, presenting a concise summary of the modification.

### Commit Subject Line Requirements

The commit subject line must never exceed fifty characters in length, measured as the count of characters from the type prefix through the final word of the description. This limitation exists not as an arbitrary constraint but as a practical accommodation to the display capabilities of Git tools, version control web interfaces, and standard terminal windows, which typically truncate or wrap text at approximately this boundary. A subject line conforming to this limit remains intelligible across all platforms without interruption.

The subject line must consistently employ the imperative mood, phrasing the message as a command or instruction to the codebase rather than as a narrative description of what was done. This means that the description should read as "Add authentication support," not "Added authentication support" or "Adds authentication support." The imperative mood creates consistency across commit histories and aligns with how Git itself structures merge commit messages and revert operations.

The subject line must communicate the effect or outcome of applying the commit rather than merely restating the implementation approach. This requires considering what the change accomplishes from the perspective of the codebase rather than documenting the steps taken to accomplish it. For example, instead of "Add import_key() function," a superior subject line reads "Add support for importing external keys," because it articulates the user-facing or system-level improvement rather than the internal technical vehicle for that improvement.

The subject line should be sufficiently distinctive that it distinguishes the commit from all other commits in project history. When reviewing a log of commit subjects alone, each entry should convey unique information. A generic subject line such as "Bug fix" or even "Fix authentication module" produces ambiguity when multiple commits address different bugs within the same component. Adding specific details, such as the identifier of a ticket or the precise nature of the correction, ensures that readers can locate the relevant commit without examining each candidate entry.

### Commit Body Structure and Content

The body of a commit message appears only when additional context is required to comprehend the change. The body must be separated from the subject line by a precisely one blank line, not multiple blank lines, as Git parsing tools and platforms rely on this exact formatting to correctly distinguish subject from body. Without this separator, parsing systems cannot reliably identify where the summary ends and the detailed explanation begins.

The body should address three central questions that reviewers and future maintainers will ask when encountering the commit. The first question is why the change was necessary—what problem, gap, or opportunity prompted the modification? The second addresses what the change accomplishes at the architectural or behavioral level, answering how the implementation solves the stated problem. The third explores consequences, side effects, or impacts on other components. The body should avoid restating the implementation details visible in the code diff itself; instead, it should explain the reasoning that makes the code change intelligible to someone unfamiliar with the original problem.

Each line of the body should not exceed seventy-two characters in length, a convention established to maintain readability in standard terminal environments and to ensure that the message remains legible when piped through various Git tools and email systems. Developers should manually wrap lines at this boundary rather than relying on automatic wrapping, which may insert breaks at undesirable locations. This formatting requirement applies to the body exclusively, not to the subject line.

### Footers and Metadata

Commit footers provide metadata, external references, and breaking-change declarations that do not belong in the narrative description of the change. Footers appear at the end of the commit message, after the body, separated by at least one blank line from the body content. Each footer consists of a token (a word or hyphenated phrase), followed by either a colon-space separator or a hash-space separator, and then the footer value.

The footer token `Closes` allows the commit message to reference and automatically link to issue tracking systems by including an issue identifier (for example, `Closes #1234` on GitHub or `Closes PROJ-456` on Jira). The footer token `Reviewed-by` documents the individuals who reviewed the change prior to merge. The footer token `Refs` cites related but not directly resolved issues or pull requests. The token `BREAKING CHANGE` is reserved to indicate that the commit introduces backward-incompatible modifications to the public API or existing behavior; this token holds special significance in automated versioning systems, as it signals the need for a major version bump under semantic versioning conventions.

When a footer token includes multiple words, each word must be separated by hyphens rather than spaces, as whitespace is used to demarcate the boundary between footer tokens and footer values. The token `BREAKING CHANGE` is a permissible exception to this rule. A footer's value may span multiple lines, but parsing must terminate upon encountering the next valid footer token.

## Conventional Commits Specification

The [Conventional Commits specification 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/) establishes a lightweight convention that layers semantic structure atop commit messages, enabling both human interpretation and machine automation. Adherence to Conventional Commits is mandatory for this project.

### Type Classification System

The commit type serves as the categorical classifier that determines how automated systems interpret the change. Six primary types cover the vast majority of commits encountered in software projects.

The type `feat` indicates the introduction of a new feature to the codebase. Feature commits, under semantic versioning conventions, trigger a minor version increment. The type `fix` denotes a commit that patches a bug or defect in existing functionality. Bug-fix commits trigger a patch version increment. The type `refactor` describes a change to code structure, organization, or clarity without altering the observable behavior or public interface; this classification explicitly excludes bug fixes, even when a refactoring inadvertently resolves an issue. The type `docs` applies to commits that modify documentation, readme files, or code comments exclusively, without touching production code. The type `style` refers to formatting, whitespace, semicolon insertion, or other presentational changes that do not alter the code's execution or meaning. The type `test` applies to the addition, modification, or removal of test coverage, whether unit tests, integration tests, or end-to-end tests.

Additional types recognized by extended conventions include `chore` for maintenance activities such as dependency updates, build configuration modifications, or repository housekeeping that do not require a version increment; `perf` for performance optimizations that maintain behavioral equivalence; and `ci` for changes to continuous integration configuration files, workflows, or scripts.

The critical distinction between `fix` and `refactor` frequently causes confusion and requires explicit attention. A `refactor` commit must leave the observable behavior of the system unchanged; the codebase should function identically before and after the commit is applied. If a refactoring effort incidentally uncovers and resolves a bug, the commit should be classified as `fix`, not `refactor`, because the change has an impact beyond restructuring. Accuracy in type classification is essential because changelog automation and semantic versioning systems rely on this distinction to determine whether a version increment is appropriate.

### Scope Definition and Consistency

An optional scope element provides additional context about which component, module, or domain the change affects. The scope must be enclosed in parentheses immediately following the type and before the colon separator. Scope tokens should be brief, typically a single word or hyphenated compound. Examples of scope tokens include `auth` for authentication-related changes, `api` for application programming interface modifications, `ui` for user interface adjustments, `database` for data layer changes, or `deps` for dependency updates.

Scope consistency across a project is more valuable than exhaustive documentation of every possible scope. Once a project establishes that `deps` refers to dependency updates or `github` refers to GitHub-specific configuration, every subsequent commit involving those concerns should use the same scope token. Inconsistent scope usage defeats the purpose of scoping, as it prevents readers from confidently searching the commit history for all changes affecting a particular component.

### Breaking Change Signaling

A commit that introduces a breaking change—a modification that alters the public API, removes a feature, or changes existing behavior in a backward-incompatible manner—must signal this explicitly to downstream consumers and automated systems. Two mechanisms exist for signaling breaking changes, and best practice recommends employing both when clarity is furthered by their combination.

The first mechanism appends an exclamation mark immediately after the type or scope and before the colon separator. Examples include `feat!: remove deprecated login endpoint` or `feat(api)!: change user authentication flow`. This signaling appears directly in the subject line and provides immediate visual prominence.

The second mechanism employs a `BREAKING CHANGE:` footer in the message body or footer section. The footer value should provide a detailed explanation of what changed and what migration path consumers should follow. An example footer reads: `BREAKING CHANGE: The /api/v1/login endpoint has been removed. Clients must use /api/v2/auth/login instead.` Alternatively, the footer can cite a specific section of the body where the breaking change is described in detail.

Breaking changes warrant semantic version major increments under [Semantic Versioning 2.0.0](https://semver.org/) conventions. A project must never ship a breaking change without at least one of these two signals, and complex or non-obvious breaking changes should employ both mechanisms to ensure clarity.

### Practical Examples of Commit Messages

An example of a minimal commit message addressing a simple bug fix without need for extended explanation reads:

```
fix: prevent racing of requests
```

An example of a commit with a descriptive subject and explanatory body reads:

```
feat: add OAuth2 login flow

Implement OAuth2 authentication to replace the deprecated SAML workflow.
Users can now authenticate using their GitHub, Google, or Microsoft
accounts. SAML-based login remains available during the migration period.

BREAKING CHANGE: The /api/auth/saml endpoint will be removed on 2026-07-01.
Applications must migrate to /api/auth/oauth2 by that date.

Closes #456
Refs #123
```

An example of a refactoring commit with scope clarification reads:

```
refactor(database): simplify query builder interface

The QueryBuilder class interface was simplified to reduce cognitive load
for new developers and eliminate redundant method overloads. Performance
characteristics remain unchanged, and all existing tests pass without
modification.
```

## Pull Request Management

Pull requests serve as the mechanism through which code changes undergo peer review, automated testing, and quality assurance before integration into the mainline codebase. A well-structured pull request facilitates rapid, thorough review and establishes a clear conversation between the author and reviewers.

### Pull Request Title Format

The pull request title should follow the Conventional Commits format, as the pull request title frequently becomes the squash commit message when the pull request is merged. The title must be structured as follows:

```
<type>[optional scope]: <description>
```

The same constraints that govern commit subject lines apply to pull request titles: the title must not exceed fifty characters, must employ the imperative mood, and must clearly communicate what the change accomplishes rather than merely documenting the implementation steps. A title reading "Add OAuth2 login flow" communicates the outcome; a title reading "Implement OAuth2" obscures the purpose.

When a pull request addresses a single issue or ticket, the issue identifier may optionally be appended to the title or included separately in the description. Examples include `feat: add OAuth2 login flow (Closes #456)` or `feat(api): reduce latency on user endpoint`. The specific formatting depends on the team's conventions, but consistency must be maintained across the project.

### Pull Request Description Structure

The pull request description should not be a direct copy of the commit message. The commit message documents implementation details; the pull request description addresses the human reviewers who must assess the correctness, completeness, and appropriateness of the change. The pull request description should answer the questions that reviewers will ask and provide evidence supporting the correctness of the implementation.

The description should open with a statement of context and motivation—what problem is this pull request solving, or what opportunity is it addressing? For a bug fix, context includes a reproduction case or description of the failure mode. For a feature, context includes the user need or business justification. For a refactoring, context includes the technical debt being paid down or the quality improvement being sought.

Following the context section, the description should detail the changes made, organizing them by functional area or logical grouping. Instead of providing a line-by-line walkthrough of code changes, the description should communicate the architecture of the solution at a level of abstraction that makes the diff intelligible. If the pull request spans multiple distinct components, each should be addressed separately.

The description should include evidence demonstrating that the change accomplishes its intended purpose. For a bug fix, this evidence includes test cases that would fail before the change and pass after. For a feature, this evidence includes demonstration of the new capability, such as screenshots of new user interface elements or descriptions of new API endpoints. For performance changes, this evidence includes benchmark results, load test outcomes, or profiling data showing the improvement.

The description should explicitly note any testing performed, including the environments in which testing occurred, the test cases executed, and the results obtained. If manual testing was performed, describe the steps taken and the outcomes observed. If automated test coverage was added or modified, note the extent of that coverage. If testing was particularly difficult or incomplete, explicitly state this concern, as reviewers should be aware of gaps in validation.

The description should identify any breaking changes, dependencies on other pull requests or external systems, impacts on other services or consumers, and deployment considerations. A reviewer should never encounter a surprising breaking change within the diff; breaking changes must be called out explicitly in the description.

### Pull Request Template Implementation

Most platforms supporting pull requests—including GitHub, GitLab, and Bitbucket—allow the repository owner to define a template that automatically populates the pull request description field when a new pull request is created. Templates provide three specific benefits. First, templates ensure that all pull requests include essential information, reducing instances where reviewers must request clarification or additional details. Second, templates serve as documentation for new contributors about project conventions and expectations. Third, templates can encode checklists that catch common errors or oversights before code review begins.

A pull request template should include the following sections, organized in this sequence:

The description section should prompt the author to provide a summary of the change and its motivation, emphasizing the context and problem being addressed. The prompt should be brief and should not assume the author has read extensive documentation.

The type of change section should include checkboxes allowing the author to indicate whether the pull request represents a feature addition, a bug fix, a refactoring, a documentation update, or a breaking change. This categorization mirrors the Conventional Commits type system and ensures alignment between the pull request and eventual commit classification.

The testing section should prompt the author to describe what tests were executed, in what environments, and with what results. If the pull request includes new test coverage, the section should ask for a description of test cases and their purpose.

The breaking changes section should include a binary checkbox asking whether the pull request introduces a breaking change, with a follow-up prompt asking for the migration path for consumers if the answer is affirmative.

The checklist section should include items verifying that the author has completed required tasks before requesting review. Common items include verification that all tests pass, that documentation has been updated if appropriate, that no hardcoded secrets or credentials appear in the code, and that the change does not introduce new security vulnerabilities.

The related issues section should prompt the author to link the pull request to the issue tracking system using keywords such as `Closes`, `Resolves`, or `Fixes` followed by the issue identifier. These keywords cause the issue to be automatically closed when the pull request is merged, maintaining consistency between the code repository and the issue tracker.

An example GitHub pull request template appears as follows:

```markdown
## Description

Brief summary of changes and motivation.

## Related Issue

Closes #

## Type of Change

- [ ] Bug fix
- [ ] New feature
- [ ] Refactoring
- [ ] Documentation update
- [ ] Breaking change

## Testing

Describe the testing performed:

- Environments tested
- Test cases executed
- Results

## Breaking Changes

- [ ] This PR introduces breaking changes
  - If yes, describe migration path:

## Checklist

- [ ] Tests pass locally
- [ ] Documentation updated
- [ ] No hardcoded secrets or credentials
- [ ] Code follows project style guidelines
- [ ] Self-review completed

## Related Issues

Links to GitHub issues, Jira tickets, or other references.
```

### Pull Request Size and Scope

Pull requests should remain focused, addressing a single logical change or concern. An ideal pull request modifies between three hundred and five hundred lines of code. This size constraint serves practical purposes: smaller pull requests are reviewed more thoroughly, are integrated more rapidly, and contribute less risk if an issue is discovered after merge.

When a change naturally encompasses more than five hundred lines, the author should reassess whether the change can be logically subdivided into smaller pull requests with independent value. Splitting a large change into a sequence of smaller pull requests, where each pull request passes tests and functions independently, reduces review burden and accelerates the integration of complete features.

If a change must remain large due to architectural constraints or integration requirements, the author should explicitly state the reason in the pull request description and provide additional testing evidence and clarity to compensate for the increased scope.

## Naming Conventions for Branches

Branch naming conventions establish patterns that communicate the purpose and status of a branch, facilitate scripted operations on groups of branches, and improve navigability of the repository.

### Branch Naming Format

A branch name should follow the pattern:

```
<type>/<issue-id>-<short-description>
```

The type element should be one of the following: `feature` for new feature development, `bugfix` for bug corrections, `hotfix` for production defects requiring expedited resolution, `refactor` for structural improvements, `docs` for documentation updates, `test` for test development, or `chore` for maintenance work. The issue identifier should be the tracking system reference (for example, `456` for GitHub issue 456, or `PROJ-456` for Jira project PROJ, issue 456). The short description should be a hyphenated summary of the branch's purpose, using lowercase letters and hyphens, without spaces.

Examples of properly formatted branch names include `feature/456-oauth2-login-flow`, `bugfix/789-fix-user-validation-error`, `hotfix/SECURITY-123-password-reset-vulnerability`, and `refactor/metadata-simplify-database-queries`.

Branch names should avoid using special characters, uppercase letters, or spaces, as these may cause issues with scripting, shell interpretation, or version control tooling. Branch names should not include prefixes like `wip` (work in progress) or `temp` (temporary), as these encourage abandonment of branches and accumulation of stale branches that complicate repository maintenance.

## Implementation Guidelines

### Enforcing Conventions with Tooling

Teams should employ automated tooling to enforce commit message and pull request conventions, reducing the cognitive load on individual developers and eliminating ambiguity about adherence.

Pre-commit hooks can validate commit messages before they are created. Tools such as [commitlint](https://commitlint.js.org/) parse commit messages against the Conventional Commits specification and reject commits with malformed messages. Repositories should configure commitlint with a configuration file specifying the permitted types, maximum lengths, and scope constraints.

Continuous integration workflows should validate pull request titles and descriptions. Automated checks can verify that pull request titles conform to the Conventional Commits format, that descriptions include required sections, and that code changes do not introduce hardcoded credentials or other security issues.

GitHub branch protection rules can enforce that pull requests receive approval from a designated number of reviewers before merge. Rules can require that automated status checks (such as test suites or linting tools) pass before merge is permitted. Rules can prevent force pushes or deletion of protected branches.

### Commit Hygiene and History Management

Commits should be created atomically—each commit should represent a single, logically coherent change. This practice enables future developers to understand each change in isolation and facilitates identifying the commit that introduced a particular bug through binary search operations.

Developers should avoid creating "work in progress" commits that serve as intermediate save points. Instead, developers should stage changes selectively using `git add --patch` to commit only related changes within a single logical unit. When a commit is premature or incomplete, developers should amend the commit using `git commit --amend` rather than creating subsequent cleanup commits.

Large refactoring changes that restructure code organization should be committed separately from changes that modify behavior within that restructured code. This separation allows reviewers to verify that the refactoring preserves behavior while functional changes are reviewed independently.

Developers should not rewrite shared history through force pushing. Once commits have been pushed to a shared repository and reviewed by other developers, rewriting history creates confusion and may cause loss of work. Force pushing should be reserved for personal branches that have not been integrated into the mainline branch.

### Review Practices and Standards

Reviewers should prioritize understanding the context and motivation of a change before examining the code implementation. The pull request description, commit messages, and issue references should provide this context. Reviewers should ask themselves whether the change solves the stated problem and whether the solution represents a reasonable approach given project constraints and conventions.

Reviewers should verify that commit messages follow conventions, that pull request descriptions adequately explain changes, and that test coverage is appropriate. While code review tools can enforce style and syntax rules, human reviewers should assess whether the code represents clear, maintainable solutions to the stated problems.

Reviewers should distinguish between blocking concerns (issues that must be resolved before merge) and suggestions for future improvement. Blocking concerns include test failures, security issues, breaking changes that are not adequately documented, and code that contradicts project conventions. Suggestions for future improvement include performance optimizations that do not address stated performance requirements and refactoring improvements that are tangential to the stated purpose of the pull request.

### Documentation of Conventions

Each project repository should include a `CONTRIBUTING.md` file at the root level that documents commit and pull request conventions, branch naming standards, and the process for submitting pull requests. The `CONTRIBUTING.md` file should reference this guide and should highlight any project-specific conventions or deviations from the standards documented here.

Repositories should include pull request and commit message templates in the `.github/` directory (for GitHub) or `.gitlab/` directory (for GitLab), so that these templates appear automatically when developers create pull requests or write commit messages.

## Standards and References

This guide adheres to the following international standards and authoritative references:

[Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/) establishes the normative specification for structured commit messages that are both human-readable and machine-parseable.

[Semantic Versioning 2.0.0](https://semver.org/) defines the version numbering scheme that integrates with Conventional Commits to enable automated version management.

[ISO 24495-1:2023](https://www.iso.org/standard/78994.html) addresses plain language and accessibility in written communication.

[Microsoft's Engineering Playbook on Code Reviews and Pull Requests](https://github.com/microsoft/code-with-engineering-playbook/blob/main/docs/code-reviews/pull-requests.md) documents consensus practices from a major enterprise software development organization.

[Git Official Documentation](https://git-scm.com/docs) provides authoritative guidance on Git command usage and best practices.

[IEEE Editorial Style Manual](https://www.ieee.org/publications_services/publications/style_manual.html) establishes conventions for clear, precise technical writing.

---

#git-workflows #version-control #pull-requests #commit-conventions #semantic-commits #code-review #branch-management
