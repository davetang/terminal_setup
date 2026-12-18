- terminal_setup extras (davetang/terminal_setup):

- Encrypt to your own key file, without a separate recipients file:

`age -e -i {{path/to/key.txt}} -o {{path/to/file.age}} {{path/to/file}}`

- Encrypt a whole directory:

`tar czf - {{path/to/directory}} | age -R {{path/to/recipients.txt}} > {{path/to/archive.tar.gz.age}}`

- Encrypt to ASCII-armoured text, to paste into email or chat:

`age -a -R {{path/to/recipients.txt}} {{path/to/file}}`

- Encrypt to an SSH public key (works, but it is not post-quantum, so age warns):

`age -R {{~/.ssh/id_ed25519.pub}} -o {{path/to/file.age}} {{path/to/file}}`

- Decrypt with a passphrase-protected key (age prompts for the key's passphrase):

`age -d -i {{path/to/key.age}} {{path/to/file.age}}`
