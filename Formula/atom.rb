class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/refs/tags/cli-v0.5.32.tar.gz"
  sha256 "7aa23bd8fd969ec976d180fbf6cd00fbfbc08ad8f0b97fbdb00e6f9730f3c8e9"
  license "Apache-2.0"

  def install
    libexec.install %w[atom_client.py local_skills.py motion_image.py newsletter_storyboard.py
                       media_scene.py media_render.py media_effects.py media_style.py
                       media_style_preview.py scene_assets.py media_audio.py media_review.py media_package.py]
    libexec.install "style_profiles"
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
