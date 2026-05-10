from prefab_ui.app import PrefabApp
from prefab_ui.components import Badge, Card, CardContent, CardHeader, CardTitle, Column, H1, H3, Muted, Row, Text

with PrefabApp(css_class="max-w-5xl mx-auto p-6") as app:
    with Card():
        with CardHeader():
            CardTitle("Prompt Cost Calculator")
        with CardContent():
            with Column(gap=5):
                with Row(gap=2):
                    Badge("Live Source: live_litellm_github", variant="success")
                    Badge("Updated: 2026-05-09 08:44:55", variant="default")
                    Badge("Mode: quoted_prompt", variant="default")

                with Column(gap=1):
                    H3("Prompt Scope")
                    Muted("Analyzed prompt: Explain the encoder-decoder transformer architecture and what are the advancements it brought to the field of AI")
                    Muted("Chars used for estimate: 112 / raw chars: 296")

                with Row(gap=6):
                    with Column(gap=1):
                        Muted("Input Tokens")
                        H1("28")
                    with Column(gap=1):
                        Muted("Output Tokens")
                        H1("21")
                    with Column(gap=1):
                        Muted("Total Tokens")
                        H1("49")
                    with Column(gap=1):
                        Muted("Cheapest")
                        H1("gpt-4o-mini")

                H3("Model Comparison")
                with Row(gap=4):
                    Muted("Model")
                    Muted("Provider")
                    Muted("Input Price")
                    Muted("Output Price")
                    Muted("Est. Cost")
                    Muted("Status")
                    Muted("Rank")
                with Row(gap=4):
                    Text("gpt-4o-mini")
                    Muted("Openai")
                    Muted("In $0.15/1M")
                    Muted("Out $0.60/1M")
                    Text("$0.000017")
                    Badge("OK", variant="success")
                    Badge("Cheapest", variant="default")
                with Row(gap=4):
                    Text("claude-4-5-haiku")
                    Muted("Anthropic")
                    Muted("In $1.00/1M")
                    Muted("Out $5.00/1M")
                    Text("$0.000133")
                    Badge("OK", variant="success")
                    Muted("-")
                with Row(gap=4):
                    Text("gpt-4o")
                    Muted("Openai")
                    Muted("In $2.50/1M")
                    Muted("Out $10.00/1M")
                    Text("$0.000280")
                    Badge("OK", variant="success")
                    Muted("-")

                H3("History")
                Muted("Sparkline: ▆▅██")
                Muted("Saved runs: 4")
                Muted("Total spend (cheapest path): $0.000034")
                Muted("Average spend per run: $0.000008")

                with Column(gap=2):
                    H3("Recent Runs")
                with Row(gap=3):
                    Muted("2026-05-09 08:44:43")
                    Text("gpt-4o-mini")
                    Muted("$0.000017")
                with Row(gap=3):
                    Muted("2026-05-08 22:01:51")
                    Text("gpt-4o-mini")
                    Muted("$0.000007")
                with Row(gap=3):
                    Muted("2026-05-08 21:39:47")
                    Text("gpt-4o-mini")
                    Muted("$0.000004")
                with Row(gap=3):
                    Muted("2026-05-06 05:48:34")
                    Text("gpt-4o-mini")
                    Muted("$0.000006")
