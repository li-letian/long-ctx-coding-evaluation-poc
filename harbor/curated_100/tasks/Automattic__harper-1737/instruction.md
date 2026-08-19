# Automattic__harper-1737


Exclude Files
In VSCode, is there anyway to exclude files that Harper checks? I have a text file that I use to track tasks and Harper views all the lines in that file as an issue, largely reporting that they are too long. I have to manually tell Harper to ignore those lines, which works until I need to type "DONE" or whatever. That leads Harper to view those lines as an error once again. If I could tell Harper to exclude a specific file, or file type, that would be wonderful. 

I looked at the Harper help files and did a search to see if this has been asked previously, but didn't find anything. If I have missed something I would appreciate being pointed towards it.

Elwood
[VSCode Extension] Be able to exclude by filetype
## Note

## Description

When working with certain filetypes, there are times where acronyms, internal naming conventions that can be falsely flagged are being used. Being able to exclude by filetype would eliminate the issue, allowing for a less  cluttered workspace when you know some things are spelled oddly.

## Component

- VS Code extension
- The `harper-ls` language server
- `harper.js`


## Use Cases


When working with Solidity (.sol) files, "unit's" are used and Harper considers that word wrong. Also naming conventions for variables can be falsely flagged: "prevPrize"


@mcecode
