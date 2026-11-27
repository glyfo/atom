class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/e8992b0.tar.gz"
  sha256 "5634c0f92f0355baabb2020f78c15f6481bc246be6d672a34e25c7d2eb14b047"
  version "0.1.0"
  license "MIT"

  depends_on "python@3.12"

  def install
    libexec.install "atom_client.py"
    (bin/"atom").write_env_script libexec/"atom_client.py", PATH: "#{Formula["python@3.12"].opt_bin}:$PATH"
  end

  test do
    assert_match "connect", shell_output("#{bin}/atom --help")
  end
end
