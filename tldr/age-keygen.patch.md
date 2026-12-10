- terminal-setup extras (davetang/terminal-setup):

- Generate a key pair protected by a passphrase (the public key goes to `stderr`):

`age-keygen | age -p -o {{path/to/key.age}}`

- Write the public key(s) to a recipients file, ready for `age -R`:

`age-keygen -y {{path/to/key.txt}} > {{path/to/recipients.txt}}`

- Generate a classic X25519 key, for age clients older than v1.3 (not post-quantum):

`age-keygen -pq=false -o {{path/to/key.txt}}`
