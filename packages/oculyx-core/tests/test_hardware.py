from oculyx.core.hardware import (
    Probes,
    Tier,
    classify_tier,
    detect_hardware,
    parse_nvidia_smi,
)
from oculyx.core.runtime_probe import ProviderCheck, probe_onnx_providers

LAPTOP_4050 = "NVIDIA GeForce RTX 4050 Laptop GPU, 6141, 6000, 581.86\n"


def make_probes(**overrides) -> Probes:
    base = {
        "system": lambda: "Windows",
        "machine": lambda: "AMD64",
        "cpu_name": lambda: "test-cpu",
        "cpu_threads": lambda: 8,
        "ram_total_mb": lambda: 16000,
        "nvidia_smi": lambda: None,
        "read_text": lambda path: None,
        "exists": lambda path: False,
        "onnx_providers": lambda: [],
    }
    base.update(overrides)
    return Probes(**base)


def test_parse_nvidia_smi_reads_all_columns():
    (gpu,) = parse_nvidia_smi(LAPTOP_4050)
    assert gpu.name == "NVIDIA GeForce RTX 4050 Laptop GPU"
    assert gpu.vram_total_mb == 6141
    assert gpu.vram_free_mb == 6000
    assert gpu.driver == "581.86"


def test_parse_nvidia_smi_ignores_garbage():
    assert parse_nvidia_smi("NVIDIA-SMI has failed\n") == ()
    assert parse_nvidia_smi(None) == ()


def test_six_gb_laptop_is_gpu_small():
    report = detect_hardware(make_probes(nvidia_smi=lambda: LAPTOP_4050))
    assert classify_tier(report).tier is Tier.GPU_SMALL


def test_big_gpu_is_gpu_large():
    smi = "NVIDIA RTX 4090, 24564, 24000, 560.0\n"
    report = detect_hardware(make_probes(nvidia_smi=lambda: smi))
    assert classify_tier(report).tier is Tier.GPU_LARGE


def test_tiny_gpu_falls_back_to_cpu_tier():
    smi = "NVIDIA GeForce GT 1030, 2048, 2000, 500.0\n"
    assessment = classify_tier(detect_hardware(make_probes(nvidia_smi=lambda: smi)))
    assert assessment.tier is Tier.CPU
    assert "floor" in assessment.reasons[0]


def test_no_gpu_is_cpu_tier():
    assert classify_tier(detect_hardware(make_probes())).tier is Tier.CPU


def test_apple_silicon():
    probes = make_probes(system=lambda: "Darwin", machine=lambda: "arm64")
    assessment = classify_tier(detect_hardware(probes))
    assert assessment.tier is Tier.APPLE_SILICON
    assert any("Unmeasured" in c for c in assessment.caveats)


def test_intel_mac_is_not_apple_silicon():
    probes = make_probes(system=lambda: "Darwin", machine=lambda: "x86_64")
    assert classify_tier(detect_hardware(probes)).tier is Tier.CPU


def test_jetson_from_device_tree():
    probes = make_probes(
        system=lambda: "Linux",
        machine=lambda: "aarch64",
        read_text=lambda path: "NVIDIA Jetson Orin Nano Developer Kit",
    )
    assert classify_tier(detect_hardware(probes)).tier is Tier.JETSON


def test_generic_arm_linux_is_not_jetson():
    probes = make_probes(
        system=lambda: "Linux",
        machine=lambda: "aarch64",
        read_text=lambda path: "Raspberry Pi 5",
    )
    assert classify_tier(detect_hardware(probes)).tier is Tier.CPU


def test_gpu_with_unusable_cuda_runtime_is_flagged():
    providers = [
        ProviderCheck("CUDAExecutionProvider", True, False, "session fell back to ['CPU']"),
        ProviderCheck("CPUExecutionProvider", True, True),
    ]
    report = detect_hardware(make_probes(nvidia_smi=lambda: LAPTOP_4050, onnx_providers=lambda: providers))
    assessment = classify_tier(report)
    assert assessment.tier is Tier.GPU_SMALL
    assert any("cannot use it" in c for c in assessment.caveats)


def test_cpu_provider_probe_runs_a_real_session():
    # CPUExecutionProvider ships with every onnxruntime build; this exercises the probe model.
    checks = {c.name: c for c in probe_onnx_providers(("CPUExecutionProvider",))}
    if not checks:  # onnxruntime not installed in this environment
        return
    assert checks["CPUExecutionProvider"].usable


def test_unlisted_provider_is_reported_unusable():
    checks = probe_onnx_providers(("NoSuchExecutionProvider",))
    if checks:
        assert not checks[0].listed and not checks[0].usable
