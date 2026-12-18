# This copy is a template: tools/update_formula.py sets the url and sha256 of a real
# release (and attaches the result to each release as swai.rb). Do not install from it.
class Swai < Formula
  desc "Git merge previews for agents working in parallel worktrees"
  homepage "https://github.com/twest0001/swai"
  url "https://github.com/twest0001/swai/releases/download/v0.1.9/swai.pyz"
  sha256 "0000000000000000000000000000000000000000000000000000000000000000"
  license "Apache-2.0"

  depends_on "git"
  depends_on "python@3.13"

  def install
    python = Formula["python@3.13"].opt_bin/"python3.13"
    libexec.install "swai.pyz"
    (bin/"swai").write <<~SH
      #!/bin/sh
      exec "#{python}" "#{libexec}/swai.pyz" "$@"
    SH
    (bin/"swai-store").write <<~SH
      #!/bin/sh
      exec "#{python}" "#{libexec}/swai.pyz" store "$@"
    SH
    chmod 0755, [bin/"swai", bin/"swai-store"]
  end

  def caveats
    <<~EOS
      Symbol-level warnings (swai overlap --symbols) need tree-sitter, which this
      formula does not install. See the README for the pip install line.
    EOS
  end

  test do
    assert_match "swai #{version}", shell_output("#{bin}/swai --version")
    assert_match "swai-store #{version}", shell_output("#{bin}/swai-store --version")
    assert_match "Using swai in a Git checkout", shell_output("#{bin}/swai init")

    # Two branches that edit the same line must be reported, with exit status 2.
    git = ["git", "-c", "user.name=brew", "-c", "user.email=brew.invalid"]
    system "git", "init", "-q", "-b", "main"
    (testpath/"file.txt").write "one\ntwo\nthree\n"
    system(*git, "add", "file.txt")
    system(*git, "commit", "-q", "-m", "base")
    system "git", "checkout", "-q", "-b", "side"
    (testpath/"file.txt").write "one\nside\nthree\n"
    system(*git, "commit", "-q", "-a", "-m", "side")
    system "git", "checkout", "-q", "main"
    assert_match "0 conflicting path", shell_output("#{bin}/swai overlap --target side --precise --check 2>&1")
    (testpath/"file.txt").write "one\nmain\nthree\n"
    system(*git, "commit", "-q", "-a", "-m", "main")
    assert_match "Conflict", shell_output("#{bin}/swai overlap --target side --precise --check 2>&1", 2)
  end
end
