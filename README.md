# Wyrd grammars

Prebuilt [tree-sitter](https://tree-sitter.github.io) grammars for
[Wyrd](https://github.com/NitinC09/wyrd), so it can highlight a language without a C
compiler on your machine, and Helix's themes for those without Helix installed.

Releases follow Wyrd's versions: `v0.1.0` is for Wyrd 0.1, and a later rebuild for
the same Wyrd, say after a Helix update, is `v0.1.1`. A published version never
changes. Each is built from the Helix commit Wyrd pins and holds:

- `grammars-<platform>.tar.gz` with one library per grammar in Helix's
  `languages.toml`, for `x86_64-unknown-linux-gnu`, `aarch64-unknown-linux-gnu`,
  `aarch64-apple-darwin` and `x86_64-pc-windows-msvc`.
- `queries.tar.gz` with Helix's highlight queries.
- `themes.tar.gz` with Helix's themes, from Wyrd 0.4.
- `SHA256SUMS` for the above.

Wyrd downloads the archive for its platform once, the first time it needs a grammar.
It keeps the checksum of every archive in its own repository and refuses anything
that does not match. A grammar missing here, or an archive that fails its checksum,
is compiled locally instead.

## Building a release

Run the **Build grammars** workflow with the version and the full Helix commit. It
publishes only once every platform has built. To try a few grammars
locally:

```sh
HELIX_REV=<commit> sh fetch-helix.sh helix runtime/queries runtime/themes LICENSE
python3 build.py helix out --target x86_64-unknown-linux-gnu --only rust toml
python3 build.py helix out --queries
python3 build.py helix out --themes
```

The compile steps follow Helix's own grammar builder.

## Credits

Built from Helix's language list, queries and themes and the tree-sitter grammars it names.
See [CREDITS.md](CREDITS.md).

## License

The scripts here are under the [Mozilla Public License 2.0](LICENSE), like Wyrd and
Helix.

What the releases contain is not ours. Each grammar keeps its own license, mostly MIT,
and every grammar archive carries `THIRD_PARTY_LICENSES.txt` with each grammar's
license, source and revision. The queries come from Helix and are under its MPL-2.0;
the queries archive carries Helix's license as `LICENSE-helix.txt`.
