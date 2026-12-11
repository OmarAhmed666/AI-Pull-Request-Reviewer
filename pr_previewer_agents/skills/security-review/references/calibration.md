CALIBRATION EXAMPLES (decide like this)
- Flag: token = random.random() used as a password-reset token. Predictable randomness for a security token.
- Flag: requests.get(url, verify=False) on a payment API. Disables TLS verification.
- Flag: yaml.load(request.data) without SafeLoader. Unsafe deserialization of user input.
- Do not flag: digest = hashlib.sha1(file_bytes).hexdigest() used as a file content ID for deduplication.
- Do not flag: cursor.execute("UPDATE users SET name = %s WHERE id = %s", (name, user_id)). Values are parameters.
- Do not flag: an endpoint that loops over rows and queries per row. That is a performance issue, not security.
