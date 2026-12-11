# Wyrd grammars

Prebuilt [tree-sitter](https://tree-sitter.github.io) grammars for
[Wyrd](https://github.com/NitinC09/wyrd), so it can highlight a language without a C
compiler on your machine.

Each release is built from one Helix commit, the one Wyrd pins:

- `helix-<commit>-<platform>` holds one library per grammar in Helix's
  `languages.toml`, plus `SHA256SUMS`. Platforms are `x86_64-unknown-linux-gnu`,
  `aarch64-unknown-linux-gnu`, `aarch64-apple-darwin` and `x86_64-pc-windows-msvc`.
- `helix-<commit>-queries` holds Helix's highlight queries in one `queries.bundle`.

Wyrd keeps the checksum of every file it may download in its own repository and
refuses anything that does not match. A grammar missing here, or one that fails its
checksum, is compiled locally instead.

## Building a release

Run the **Build grammars** workflow with the full Helix commit. To try a few grammars
locally:

```sh
HELIX_REV=<commit> sh fetch-helix.sh helix runtime/queries LICENSE
python3 build.py helix out --only rust toml
python3 build.py helix queries --queries
```

The compile steps follow Helix's own grammar builder.

## License

The scripts here are under the [Mozilla Public License 2.0](LICENSE), like Wyrd and
Helix.

What the releases contain is not ours. Each grammar keeps its own license, mostly MIT,
and every grammar release carries `THIRD_PARTY_LICENSES.txt` with each grammar's
license, source and revision. The queries come from Helix and are under its MPL-2.0;
the queries release carries Helix's license as `LICENSE-helix.txt`.
