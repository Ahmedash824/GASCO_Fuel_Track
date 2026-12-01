import 'package:camera/camera.dart';
import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';

/// Takes an evidence photo and returns the file path (null if cancelled).
/// The real implementation uses the in-app camera only: there is no gallery option,
/// so an old photo cannot be submitted as new evidence.
abstract class PhotoCapturer {
  Future<String?> capture(BuildContext context, String kind);
}

class CameraCapturer implements PhotoCapturer {
  @override
  Future<String?> capture(BuildContext context, String kind) =>
      Navigator.of(context).push<String>(
        MaterialPageRoute(
            builder: (_) => CameraScreen(kind: kind), fullscreenDialog: true),
      );
}

/// Full-screen camera with a framing guide ("fit the whole receipt in the frame").
class CameraScreen extends StatefulWidget {
  const CameraScreen({super.key, required this.kind});

  final String kind;

  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

class _CameraScreenState extends State<CameraScreen> {
  CameraController? _controller;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _init();
  }

  Future<void> _init() async {
    try {
      final cameras = await availableCameras();
      final back = cameras.firstWhere(
        (c) => c.lensDirection == CameraLensDirection.back,
        orElse: () => cameras.first,
      );
      // "high" (720p-1080p) keeps receipts readable at a few hundred KB per photo,
      // which matters on slow mobile data.
      final controller =
          CameraController(back, ResolutionPreset.high, enableAudio: false);
      await controller.initialize();
      await controller.setFlashMode(FlashMode.auto);
      if (!mounted) return controller.dispose();
      setState(() => _controller = controller);
    } on CameraException catch (e) {
      setState(() => _error = e.code);
    } on StateError {
      setState(() => _error = 'no_camera');
    }
  }

  @override
  void dispose() {
    _controller?.dispose();
    super.dispose();
  }

  Future<void> _shoot() async {
    final controller = _controller;
    if (controller == null || _busy) return;
    setState(() => _busy = true);
    try {
      final file = await controller.takePicture();
      if (mounted) Navigator.of(context).pop(file.path);
    } on CameraException catch (e) {
      setState(() {
        _busy = false;
        _error = e.code;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final controller = _controller;
    final guide =
        widget.kind == 'odometer' ? l10n.guideOdometer : l10n.guideReceipt;
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        backgroundColor: Colors.black,
        foregroundColor: Colors.white,
        title: Text(
            widget.kind == 'odometer' ? l10n.photoOdometer : l10n.photoReceipt),
      ),
      body: _error != null
          ? Center(
              child: Text(l10n.cameraError,
                  style: const TextStyle(color: Colors.white)),
            )
          : controller == null
              ? const Center(child: CircularProgressIndicator())
              : Stack(
                  fit: StackFit.expand,
                  children: [
                    Center(child: CameraPreview(controller)),
                    // Framing guide: receipts are tall, odometers are wide.
                    Center(
                      child: FractionallySizedBox(
                        widthFactor: widget.kind == 'odometer' ? 0.85 : 0.7,
                        heightFactor: widget.kind == 'odometer' ? 0.3 : 0.75,
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            border: Border.all(color: Colors.white, width: 3),
                            borderRadius: BorderRadius.circular(12),
                          ),
                        ),
                      ),
                    ),
                    Positioned(
                      top: 16,
                      left: 16,
                      right: 16,
                      child: Text(
                        guide,
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          color: Colors.white,
                          fontSize: 18,
                          shadows: [Shadow(blurRadius: 4)],
                        ),
                      ),
                    ),
                    Positioned(
                      bottom: 32,
                      left: 0,
                      right: 0,
                      child: Center(
                        child: SizedBox.square(
                          dimension: 80,
                          child: FloatingActionButton(
                            key: const Key('shutter'),
                            onPressed: _busy ? null : _shoot,
                            tooltip: l10n.takePhoto,
                            child: const Icon(Icons.camera_alt, size: 36),
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
    );
  }
}
