import AVFoundation
import SwiftUI

/// The camera, only for the code on your PC. It takes no pictures.
struct Scanner: UIViewRepresentable {
    let found: (String) -> Void

    func makeCoordinator() -> Eye { Eye(found) }

    func makeUIView(context: Context) -> Preview {
        let v = Preview(), eye = context.coordinator
        v.film.session = eye.session
        v.film.videoGravity = .resizeAspectFill
        eye.start()
        return v
    }

    func updateUIView(_ v: Preview, context: Context) { context.coordinator.found = found }

    static func dismantleUIView(_ v: Preview, coordinator: Eye) { coordinator.stop() }

    final class Preview: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var film: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }

        override func layoutSubviews() {
            super.layoutSubviews()
            guard let way = window?.windowScene?.interfaceOrientation, let c = film.connection, c.isVideoOrientationSupported else { return }
            c.videoOrientation = way == .landscapeLeft ? .landscapeLeft : way == .landscapeRight ? .landscapeRight : way == .portraitUpsideDown ? .portraitUpsideDown : .portrait
        }
    }

    final class Eye: NSObject, AVCaptureMetadataOutputObjectsDelegate {
        let session = AVCaptureSession()
        var found: (String) -> Void
        private let work = DispatchQueue(label: "camera")
        private var last = ""

        init(_ found: @escaping (String) -> Void) { self.found = found }

        func start() {
            work.async { [self] in
                guard session.inputs.isEmpty, let cam = AVCaptureDevice.default(for: .video), let input = try? AVCaptureDeviceInput(device: cam), session.canAddInput(input) else { return }
                let out = AVCaptureMetadataOutput()
                session.addInput(input)
                guard session.canAddOutput(out) else { return }
                session.addOutput(out)
                out.setMetadataObjectsDelegate(self, queue: .main)
                if out.availableMetadataObjectTypes.contains(.qr) { out.metadataObjectTypes = [.qr] }
                session.startRunning()
            }
        }

        func stop() { work.async { [session] in session.stopRunning() } }

        func metadataOutput(_ o: AVCaptureMetadataOutput, didOutput things: [AVMetadataObject], from c: AVCaptureConnection) {
            guard let t = (things.first as? AVMetadataMachineReadableCodeObject)?.stringValue, t != last else { return }
            last = t   // one time for each code, also when it's a wrong one
            found(t)
        }
    }
}
