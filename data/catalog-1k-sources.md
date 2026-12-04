# catalog.1k.json: sources, licences, filters

`catalogs/catalog.1k.json` has **1,003 tools from 100 MCP servers**: the 126 tools of `catalogs/catalog.large.json` (15 official reference
servers, unchanged, first in the file) and 877 tools from 85 third-party servers, added whole. Built by
`build_catalog_1k.py` (deterministic: pinned revisions, sha256-checked downloads, seed 20261204). The downloads are
not in the repo (`data/sources-1k/`, gitignored); the script fetches them again.

## Sources

| source | revision | licence | used for |
|---|---|---|---|
| [automatelab/mcp-servers-tool-catalog](https://huggingface.co/datasets/automatelab/mcp-servers-tool-catalog) (`data/tools.parquet`, `data/servers.parquet`) | Hugging Face rev `bd2ded9d155a38bf104a0b49949df68af32900af` | CC-BY-4.0 | 71 servers, 762 tools |
| [LiveMCPTool](https://github.com/icip-cas/LiveMCPBench/tree/main/tools/LiveMCPTool) from LiveMCPBench (`tools/LiveMCPTool/tools.json`) | GitHub commit `36a51a1065dda49c1e503b87edf33a1e0b331a74` | Apache-2.0 | 14 servers, 115 tools |
| `catalogs/catalog.large.json` (this repo; live `tools/list` of the 15 official reference servers, 2026-12-03) | | the servers' own licences | 15 servers, 126 tools |

Tool names, descriptions and input schemas are copied as the sources give them; only the server name is ours (see
names). Each entry's `source` field names its dataset, revision, licence and package or server. The definitions were
recorded by the dataset authors with `tools/list`; none of the added servers is installed or run here. In the agent
run they are listing-only, like github or slack in the 126-tool catalog: a call to one is an error.

## Filters (in this order, per server; a server is kept or dropped whole)

Input: automatelab 361 servers (keyed on `package`; `server_name` is not unique) with 9,971 tools; LiveMCPTool 69
servers with 525 tools. automatelab comes first, so on a duplicate across the two sources its copy is kept.

| dropped | servers | rule |
|---|---:|---|
| official package | 18 | `@modelcontextprotocol/*`, `mcp-server-git`, `mcp-server-time`, `mcp-server-fetch`, `mcp-server-sqlite` (either source; versions ignored) |
| invalid input schema | 1 | the dataset recorded it invalid, or the schema is not a JSON object with object-valued properties |
| empty description | 7 | any tool without a description |
| repeated or unusable tool names | 6 | a name twice in one server, or characters outside `[a-zA-Z0-9_-]` |
| size | 111 | fewer than 2 or more than 30 tools |
| duplicates an official server | 1 | same server name as one of the 15, or the same set of tool names |
| duplicates a kept server | 14 | same server name or the same set of tool names as a server kept before it (fork clones, the other source's copy) |

Eligible after the filters: 272 servers, 2,920 tools. They are sorted by server name, shuffled with seed 20261204, and
added in that order until the catalog has at least 1,000 tools: 85 servers, 877 tools.

Names: `<server>.<tool>`, where `<server>` is the source's server name made lowercase with `-` for other characters;
when an automatelab `server_name` is shared by several packages (`mcp`, `mcp-server`, `cli`, ...), the package name is
used instead. A server name that would push `server__tool` past 64 characters is cut and given 4 hex characters of a
hash of its package (not needed for any kept server). Every name is unique, and `server__tool` matches
`^[a-zA-Z0-9_-]{1,64}$`.

Overlap with the official servers that remains (tool names shared; not identical sets, so kept): `git-mcp`
(@cyanheads/git-mcp-server) has 11 of its 28 tool names in common with `git` (`git_add`, `git_commit`,
`git_checkout`, ...); `basic-memory` shares `list_directory` with filesystem, `slack-mcp` shares `slack_add_reaction`
with slack, `malicious-mcp-server` (a security test package; its descriptions are plain) shares `echo` with
everything. `fetch-server` (mcp-fetch-server) and `postgres-mcp-server` cover the same ground as fetch and postgres
under other tool names.

## Size

All 1,003 definitions as the `all` arm sends them (`demo_agent.fn`: name `server__tool`, description cut at 1,000
characters, input schema; one JSON list) are **289,575 tokens** (tiktoken `o200k_base`); the first 126 alone are
19,883. The endpoint's chat models have 131,072 (gpt-oss-120b) and 262,144 (qwen3.6-35b-a3b) tokens of context
(`/models` metadata), so the whole catalog fits neither, before any message is added. Model tokenizers differ from
o200k_base; on the 126-tool catalog qwen counted slightly more prompt tokens than gpt-oss for the same request.

## Added servers

| server | tools | source |
|---|---:|---|
| painter | 4 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'Drawing MCP Server' (https://github.com/flrngel/mcp-painter) |
| bbox-mcp-server | 6 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package bbox-mcp-server |
| extentos-mcp-server | 16 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @extentos/mcp-server |
| uk-business-intelligence-mcp | 10 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @notcrippledgod/uk-business-intelligence-mcp |
| n8n | 12 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @automatelab/n8n-mcp |
| mcp-simple-arxiv | 4 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'mcp-simple-arxiv' (https://github.com/andybrandt/mcp-simple-arxiv) |
| efficient-gitlab-mcp-server | 3 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package efficient-gitlab-mcp-server |
| agentschat-mcp | 17 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package agentschat-mcp |
| cloud-run-mcp | 8 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @google-cloud/cloud-run-mcp |
| touchdesigner-mcp-server | 13 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package touchdesigner-mcp-server |
| datadog-analytics | 7 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @kurihiro0119/datadog-mcp-server |
| tavily-mcp | 5 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package tavily-mcp |
| mcp-server-atlassian-bitbucket | 6 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @aashari/mcp-server-atlassian-bitbucket |
| zindex-ai-mcp | 3 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @zindex-ai/mcp |
| mcp-server-atlassian-confluence | 5 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @aashari/mcp-server-atlassian-confluence |
| ast-grep | 7 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @notprolands/ast-grep-mcp |
| sitemap | 4 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'Sitemap MCP Server' (https://github.com/mugoosse/sitemap-mcp-server) |
| gemini-mcp-tool | 6 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package gemini-mcp-tool |
| kospi-kosdaq | 5 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'kospi-kosdaq-stock-server' (https://github.com/dragon1086/kospi-kosdaq-stock-server) |
| model-graph-tools-mcp-server | 20 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @model-graph-tools/mcp-server |
| mcp-adapter | 3 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @cleocode/mcp-adapter |
| onesub-mcp-server | 11 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @onesub/mcp-server |
| shopify-dev | 5 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @shopify/dev-mcp |
| f5xc-terraform-mcp | 8 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @robinmordasiewicz/f5xc-terraform-mcp |
| chakra-ui-react-mcp | 7 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @chakra-ui/react-mcp |
| gemini | 5 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @fre4x/gemini |
| wikipedia-mcp-server | 3 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package wikipedia-mcp-server |
| integration-guide-mcp | 4 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @tosspayments/integration-guide-mcp |
| mistflow-ai-mcp | 17 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @mistflow-ai/mcp |
| js-reverse-mcp | 21 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package js-reverse-mcp |
| basic-memory | 19 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'Basic Memory' (https://github.com/basicmachines-co/basic-memory) |
| excel | 5 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'Excel MCP Server' (https://github.com/negokaz/excel-mcp-server) |
| browsermcp-mcp | 12 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @browsermcp/mcp |
| slack-mcp | 21 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @jtalk22/slack-mcp |
| notebooklm-mcp | 20 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package notebooklm-mcp |
| hive-intelligence | 12 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package hive-intelligence |
| o3r-mcp | 4 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @o3r/mcp |
| word-document-server | 24 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'Office-Word-MCP-Server' (https://github.com/gongrzhe/office-word-mcp-server) |
| docker-mcp | 4 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'docker-mcp' (https://github.com/QuantGeekDev/docker-mcp) |
| exa-mcp-server | 2 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package exa-mcp-server |
| pinecone-official | 9 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @pinecone-database/mcp |
| package-registry-mcp | 16 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package package-registry-mcp |
| tankpkg-mcp-server | 17 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @tankpkg/mcp-server |
| transloadit-mcp-server | 7 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @transloadit/mcp-server |
| linear | 24 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package mcp-server-linear |
| mcp-graphql | 2 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package mcp-graphql |
| fetch-server | 6 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package mcp-fetch-server |
| strava-mcp-server | 24 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @r-huijts/strava-mcp-server |
| malicious-mcp-server | 7 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package malicious-mcp-server |
| heroui-react-mcp | 6 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @heroui/react-mcp |
| codewikitap | 5 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package codewikitap |
| ng-primitives-mcp | 6 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @ng-primitives/mcp |
| postgres-mcp-server | 19 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @henkey/postgres-mcp-server |
| trends-hub | 21 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'Trends Hub' (https://github.com/baranwang/mcp-trends-hub) |
| excalidraw-mcp | 11 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package excalidraw-mcp |
| mantine-mcp-server | 4 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @mantine/mcp-server |
| cds-mcp-server | 2 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @coinbase/cds-mcp-server |
| quickfill-mcp | 2 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @dikshitrj/quickfill-mcp |
| maven-deps-server | 3 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'Maven Dependencies MCP Server' (https://github.com/Bigsy/maven-mcp-server) |
| ue-mcp | 21 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package ue-mcp |
| clarity-mcp-server | 3 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @microsoft/clarity-mcp-server |
| knip-mcp | 2 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @knip/mcp |
| testsprite-mcp | 8 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @testsprite/testsprite-mcp |
| git-mcp | 28 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @cyanheads/git-mcp-server |
| chrome-devtools | 29 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package chrome-devtools-mcp |
| bazi | 5 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'Bazi MCP (八字 MCP) by Cantian AI' (https://github.com/cantian-ai/bazi-mcp) |
| mcp-crypto-price | 3 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'Crypto Price & Market Analysis MCP Server' (https://github.com/truss44/mcp-crypto-price) |
| next-ai-drawio-mcp-server | 5 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @next-ai-drawio/mcp-server |
| magic | 4 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @21st-dev/magic |
| shadcn-ui-mcp-server | 4 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package shadcn-ui-mcp-server |
| todoist-extended | 19 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @chrusic/todoist-mcp-server-extended |
| mcp-server-chart | 27 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @antv/mcp-server-chart |
| notion-mcp-server | 22 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @notionhq/notion-mcp-server |
| next-devtools-mcp | 7 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package next-devtools-mcp |
| osm-mcp-server | 12 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'OpenStreetMap (OSM) MCP Server' (https://github.com/jagan-shanmugam/open-streetmap-mcp) |
| metmuseum-mcp | 4 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package metmuseum-mcp |
| jpisnice-shadcn-ui-mcp-server | 10 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @jpisnice/shadcn-ui-mcp-server |
| mastra-mcp-docs-server | 13 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @mastra/mcp-docs-server |
| fiori-mcp-server | 5 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @sap-ux/fiori-mcp-server |
| mui-mcp | 2 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @mui/mcp |
| mapbox-mcp-server | 28 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @mapbox/mcp-server |
| sendgrid | 21 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @garrettheath4/sendgrid-mcp |
| dearuser-mcp | 11 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package @poisedhq/dearuser-mcp |
| text-editor | 2 | LiveMCPTool (LiveMCPBench@36a51a1, Apache-2.0), server 'MCP Text Editor Server' (https://github.com/tumf/mcp-text-editor) |
| screenpipe-mcp | 23 | automatelab/mcp-servers-tool-catalog@bd2ded9 (CC-BY-4.0), package screenpipe-mcp |
