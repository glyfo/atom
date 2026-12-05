class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/refs/tags/cli-v0.5.38.tar.gz"
  sha256 "84cb5a9085429a3ac0e0f1ed18587a1617e5297e492796f18ea45e4e2059d93e"
  license all_of: ["Apache-2.0", "MIT"]

  resource "node" do
    on_intel do
      url "https://nodejs.org/dist/v22.20.0/node-v22.20.0-darwin-x64.tar.gz"
      sha256 "00df9c5df3e4ec6848c26b70fb47bf96492f342f4bed6b17f12d99b3a45eeecc"
    end
    on_arm do
      url "https://nodejs.org/dist/v22.20.0/node-v22.20.0-darwin-arm64.tar.gz"
      sha256 "cc04a76a09f79290194c0646f48fec40354d88969bec467789a5d55dd097f949"
    end
  end
  def install
    libexec.install %w[atom_client.py atom_skill_registry.py brand_factory.py local_skills.py media_profiles.py motion_image.py
                       newsletter_storyboard.py media_motion.py media_scene.py media_render.py media_effects.py
                       media_style.py media_style_preview.py scene_assets.py media_audio.py
                       media_tts.py media_quality.py media_hyperframes.py media_review.py
                       media_package.py voice_runtime.py]
    libexec.install %w[artifacts factory_bindings factory_runtime factories hyperframes schemas skills style_profiles voice]
    resource("node").stage do
      node_archive_dir = Dir["node-v*/"].first
      raise "Could not find the extracted Node.js archive." unless node_archive_dir

      libexec.install node_archive_dir => "node"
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
    assert_match "atom-cli 0.5.38", shell_output("#{bin}/atom --version")
    assert_match "tts:", shell_output("#{bin}/atom voice status")
  end
end
