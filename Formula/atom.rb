class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/refs/tags/cli-v0.5.43.tar.gz"
  sha256 "ab63e2be4d041a446ab5ca0772605a1110ec169198e76c6a08e5d8dffd35a6c5"
  license all_of: ["Apache-2.0", "MIT"]

  resource "node" do
    on_arm do
      url "https://nodejs.org/dist/v22.23.5/node-v22.23.5-darwin-arm64.tar.gz"
      sha256 "e7131995759b61a0170b646010d2ad35a5d37b4cb0d471f3e8317eac6f742f3d"
    end
    on_intel do
      url "https://nodejs.org/dist/v22.23.5/node-v22.23.5-darwin-x64.tar.gz"
      sha256 "c53383238206b9ae4db23c5d8a63645e2e753bec8ab51a49cc81939aa64e9422"
    end
  end

  def install
    libexec.install %w[atom_client.py atom_skill_registry.py brand_factory.py local_skills.py
                       media_profiles.py motion_image.py
                       newsletter_storyboard.py media_motion.py media_scene.py media_render.py media_effects.py
                       media_style.py media_style_preview.py scene_assets.py media_audio.py
                       media_tts.py media_quality.py media_hyperframes.py media_blocks.py media_review.py
                       newsletter_factory_stages.py newsletter_factory_reviews.py
                       media_package.py media_content.py voice_runtime.py]
    libexec.install %w[artifacts atom_media atom_skill definitions definitions-short-video factory_adapters factory_core factories hyperframes media-blocks media_profiles schemas skills
                       style_profiles voice]
    resource("node").stage do
      node_dir = libexec/"node"
      node_dir.mkpath
      %w[bin lib share].each do |entry|
        node_dir.install entry if File.exist?(entry)
      end
    end
    node_bin = libexec/"node/bin"
    ENV.prepend_path "PATH", node_bin
    ENV["HYPERFRAMES_NO_TELEMETRY"] = "1"
    system "npm", "ci", "--prefix", libexec/"hyperframes"
    system "#{libexec}/hyperframes/node_modules/.bin/hyperframes", "browser", "ensure"
    chmod 0755, libexec/"atom_client.py"
    (bin/"atom").write <<~SH
      #!/bin/sh
      export PATH="#{node_bin}:$PATH"
      exec /usr/bin/env python3 "#{libexec}/atom_client.py" "$@"
    SH
    chmod 0755, bin/"atom"
  end

  test do
    assert_match "connect", shell_output("#{bin}/atom --help")
    assert_match "atom-cli 0.5.43", shell_output("#{bin}/atom --version")
    assert_match "tts:", shell_output("#{bin}/atom voice status")
  end
end
