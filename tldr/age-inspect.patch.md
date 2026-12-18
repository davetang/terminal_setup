- terminal_setup extras (davetang/terminal_setup):

- Check whether a file is post-quantum encrypted ("yes" or "no"):

`age-inspect --json {{path/to/file.age}} | jq -r .postquantum`

- List the recipient types a file was encrypted to:

`age-inspect --json {{path/to/file.age}} | jq -r '.stanza_types[]'`
