class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/refs/tags/cli-v0.5.30.tar.gz"
  sha256 "1c9c11c05fff3b9350d40e267658f1cb2223b2e52c05753d5facbbca1b72329e"
  version "0.5.30"
  license "Apache-2.0"

  def install
    libexec.install "atom_client.py", "local_skills.py", "motion_image.py", "newsletter_storyboard.py", "media_scene.py", "media_render.py", "media_effects.py", "media_effects.py"
    chmod 0755, libexec/"atom_client.py"
    (bin/"atom").write <<~SH
      #!/bin/sh
      exec /usr/bin/env python3 "#{libexec}/atom_client.py" "$@"
    SH
    chmod 0755, bin/"atom"
  end

  test do
    assert_match "connect", shell_output("#{bin}/atom --help")
  end
end
