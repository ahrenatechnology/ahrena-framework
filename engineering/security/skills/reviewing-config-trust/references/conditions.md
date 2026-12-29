# Config trust

The conditions `reviewing-config-trust` applies. Each gives the state, how it is detected, what exempts it, and the correction. The party who gains is whoever can write the configured value and is not the component's own team.

### CFG-1 A configured address the server calls, accepted as written

- **State:** a URL, host or port from config that the server will request, validated for shape only (a scheme, a parse) and not for where it points.
- **Detect:** each config key whose value reaches an HTTP client, a socket, a database or a queue connection. Read the schema for that key.
- **Exempt:** an address only the component's own team can set; an address the network makes harmless, when the finding can name the rule that does (an egress allow-list, a security group).
- **Correct:** refuse at load an address that resolves to a private, loopback, link-local or metadata range, unless the key is documented as internal; fail the start, naming the key.

### CFG-2 A redirect followed on a configured call

- **State:** an outbound call to a configured address that follows redirects, so the answering party chooses the final destination; worse when a credential or identity header travels with it.
- **Detect:** the client options of each outbound call: the redirect mode, and which headers are attached.
- **Exempt:** a call with redirects set to manual or error; a redirect validated again against the same rule as CFG-1, with credentials dropped on a host change.
- **Correct:** do not follow; treat a 3xx as a failure of that source and fall back to what the installation declared.

### CFG-3 A configured file path that can leave its folder

- **State:** a path from config opened, read or served without being confined to a base folder.
- **Detect:** each config key that reaches a file read, a static route or a template loader; the function that joins it to a base.
- **Exempt:** a path resolved, and checked to be inside the base after resolution.
- **Correct:** refuse an absolute path and any `..` segment, resolve against the config file's own folder, check the resolved path is inside it, and fail the load otherwise.

### CFG-4 A configured value rendered to a browser

- **State:** a string from config or a remote feed placed in a link target, markup, an inline style, a stylesheet or an SVG, with no restriction on scheme or host.
- **Detect:** each config value that reaches a rendered page, a generated stylesheet or a served image.
- **Exempt:** text the framework escapes; a link target the schema restricts to an internal path or to `http` and `https`, opened with the opener cut.
- **Correct:** restrict by schema: a scheme list for links, and for style values a refusal of anything that makes the browser fetch from another host. Serve a configured image with a content policy that runs no script.

### CFG-5 A switch that opens a control

- **State:** a config or environment value that turns off a login, a signature or token check, TLS verification or a tenant filter; or a control that is skipped when its own configuration is absent.
- **Detect:** each condition around a security control that reads config or environment; what happens on the absent and on the malformed branch.
- **Exempt:** a switch the deploy module cannot set in a deployed environment, when the finding can name the line that prevents it.
- **Correct:** fail closed: absent or malformed configuration of a control refuses to start. Make the weakening value impossible to express outside development, with a build flag or a check on the environment name.

### CFG-6 A secret accepted or defaulted in config

- **State:** a schema that accepts a credential's value where a reference to the secret store was meant, or supplies a default that lets the component start without it.
- **Detect:** each credential-shaped key in the schema, and its default.
- **Exempt:** a reference (a role name, a store path); a value in a file the repository marks as development-only and the deploy module never reads.
- **Correct:** accept only the reference; refuse a literal at load; with the secret absent, refuse to start and say which path is missing.

### CFG-7 A remote source that overrides what the installation declared

- **State:** content fetched at run time merged over declared config, so the remote party can replace a link, a label or a permission the installation's owner wrote.
- **Detect:** each merge of fetched and declared content; which side wins on a key collision.
- **Exempt:** an override the repository documents as intended.
- **Correct:** the declared value wins; a colliding remote entry is dropped and logged.
