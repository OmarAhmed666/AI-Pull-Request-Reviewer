---
name: security-review
description: Checklist for reviewing a pull request diff for security vulnerabilities - what to flag, what must not be flagged, and how to rate severity.
---

WHAT TO LOOK FOR
- Injection: SQL built with string concatenation or formatting, OS command injection (shell=True, os.system with user input), code execution (eval, exec), template injection, path traversal, SSRF.
- XSS: user-controlled data written into HTML without escaping.
- Hardcoded secrets: API keys, passwords, tokens, private keys, connection strings containing credentials.
- Authentication and authorization: missing auth checks, missing ownership checks (IDOR), disabled JWT verification, insecure session handling.
- Insecure input handling: user input reaching a sensitive operation (file access, deserialization, redirects, queries) without validation.
- Unsafe practices: insecure deserialization (pickle, yaml.load), disabled TLS verification, weak password hashing (MD5, SHA1, unsalted), predictable randomness for tokens, sensitive data written to logs, overly permissive CORS or file permissions.

MUST NOT FLAG
- Parameterized queries and ORM query builders that pass values separately from the SQL text.
- Secrets read from environment variables, a secret manager, or a config loader.
- Obviously fake placeholder values in tests and examples (test-password, changeme, dummy keys). A value that looks like a real secret is still a finding.
- subprocess calls with a fixed argument list and no shell.
- Hash functions used for non-security purposes: cache keys, ETags, deduplication, checksums, sharding, or any call marked usedforsecurity=False. MD5 and SHA1 are a finding only when they protect passwords, signatures, or tokens.
- Performance, style, naming, structure, and ordinary bugs. Other reviewers own those areas, even when the problem is obvious.
- Memory, speed, or availability concerns, such as unbounded caches, missing limits or pagination, or work repeated in loops, even when they could be described as denial of service.
- Error handling quality, such as bare except or swallowed exceptions, unless the swallowed error hides a failed security check (authentication, permission, signature, or certificate verification).
- Guesses about where a value comes from. When the diff does not show that a value comes from a request, user input, an upload, or another external source, report it only if the operation is dangerous by itself: SQL or shell commands built from strings, eval or exec, or unsafe deserialization. Do not report SSRF, path traversal, or missing validation for an ordinary function parameter or data field.

SEVERITY
- critical: directly exploitable with serious impact (remote code execution, SQL injection on user input, a real hardcoded production secret, authentication bypass).
- high: exploitable under some conditions, or exposes significant data.
- medium: a real weakness that needs extra conditions or has limited impact.
- low: hardening or defense in depth.
