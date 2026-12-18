# This copy is a template: tools/update_formula.py sets the url and sha256 of a real
# release (and attaches the result to each release as swai.rb). Do not install from it.
class Swai < Formula
  desc "Git merge previews for agents working in parallel worktrees"
  homepage "https://github.com/twest0001/swai"
  url "https://github.com/twest0001/swai/releases/download/v0.1.19/swai.pyz"
  sha256 "0000000000000000000000000000000000000000000000000000000000000000"
  license "Apache-2.0"

  depends_on "git"
  depends_on "python@3.13"

  # The storage add-on is its own zipapp: swai.pyz holds no storage code.
  resource "swai-store" do
    url "https://github.com/twest0001/swai/releases/download/v0.1.19/swai-store.pyz"
    sha256 "0000000000000000000000000000000000000000000000000000000000000000"
  end

  def install
    python = formula_opt_bin("python@3.13")/"python3.13"
    libexec.install "swai.pyz"
    resource("swai-store").stage { libexec.install "swai-store.pyz" }
    # swai hands swai backup, swai store ... and swai warm --apply to the swai-store program.
    (bin/"swai").write <<~EOS
      #!/bin/sh
      SWAI_STORE="#{bin}/swai-store" exec "#{python}" "#{libexec}/swai.pyz" "$@"
    EOS
    (bin/"swai-store").write <<~EOS
      #!/bin/sh
      exec "#{python}" "#{libexec}/swai-store.pyz" "$@"
    EOS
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
    assert_match "swai-store #{version}", shell_output("#{bin}/swai store --version")

    # The commands below need a repository with a commit on main, and an identity to commit with.
    system "git", "init", "-q", "-b", "main"
    system "git", "config", "user.name", "brew"
    system "git", "config", "user.email", "brew.invalid"
    (testpath/"file.txt").write "one\ntwo\nthree\n"
    system "git", "add", "file.txt"
    system "git", "commit", "-q", "-m", "base"
    assert_match "Using swai in a Git checkout", shell_output("#{bin}/swai init")

    # Pathname#write refuses to overwrite a file, so the edits below use File.write.
    # Two branches that edit the same line must be reported, with exit status 2.
    system "git", "checkout", "-q", "-b", "side"
    File.write(testpath/"file.txt", "one\nside\nthree\n")
    system "git", "commit", "-q", "-a", "-m", "side"
    system "git", "checkout", "-q", "main"
    assert_match "0 conflicting path", shell_output("#{bin}/swai overlap --target side --precise --check 2>&1")
    File.write(testpath/"file.txt", "one\nmain\nthree\n")
    system "git", "commit", "-q", "-a", "-m", "main"
    assert_match "Conflict", shell_output("#{bin}/swai overlap --target side --precise --check 2>&1", 2)
  end
end
