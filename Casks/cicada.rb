# The Mac app, as a Homebrew cask (G182). This repository is its own tap:
#
#   brew tap rorosaga/cicada https://github.com/rorosaga/cicada
#   brew install --cask rorosaga/cicada/cicada      # the app; without --cask, the formula: backend, CLI and MCP only
#
# Only for a notarized release: Homebrew quarantines what it downloads, and Gatekeeper opens a quarantined app only
# when Apple has notarized it. `version :latest` and no sha256: `main` (this tap) is merged before CI has built
# that release's zip, so no commit here can hold its hash; docs/RELEASING.md says more. The app updates itself.
cask "cicada" do
  version :latest
  sha256 :no_check

  url "https://github.com/rorosaga/cicada/releases/latest/download/Cicada-macos-arm64.zip"
  name "Cicada"
  desc "Memory for your AI agents: a git-versioned markdown knowledge graph"
  homepage "https://github.com/rorosaga/cicada"

  depends_on arch: :arm64
  depends_on macos: :sonoma

  app "Cicada.app"

  uninstall launchctl: "com.cicada.backend",
            quit:      "com.rorosaga.cicada"

  # Never ~/cicada/memory (the person's memory) nor ~/.cicada (their settings and keys): those are theirs to delete.
  zap trash: [
    "~/Library/Caches/com.rorosaga.cicada",
    "~/Library/HTTPStorages/com.rorosaga.cicada",
    "~/Library/Preferences/com.rorosaga.cicada.plist",
    "~/Library/Saved Application State/com.rorosaga.cicada.savedState",
    "~/Library/WebKit/com.rorosaga.cicada",
  ]

  caveats <<~EOS
    Open Cicada once to finish: it sets up its memory folder (~/cicada/memory) and background service.
    Removing this cask never deletes your memory.
  EOS
end
