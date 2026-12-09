name: Update Rozetka Feed

on:
  schedule:
    - cron: "0 */2 * * *"
  workflow_dispatch:

permissions:
  contents: write

jobs:
  build-feed:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Generate Rozetka XML with AI
        env:
          GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
        run: |
          python prom_to_rozetka.py
          mv artifacts/file_generation/ttl=63d/output/malmag_rozetka_ready.xml ./malmag_rozetka_ready.xml
          rm -rf artifacts

      - name: Commit and push updated XML and AI assets
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          git add malmag_rozetka_ready.xml ai_cache.json images/
          git diff --staged --quiet || (git commit -m "Update Rozetka XML feed and AI assets" && git push)
