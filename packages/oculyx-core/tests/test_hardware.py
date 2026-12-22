from oculyx.core.hardware import detect_hardware, parse_nvidia_smi


def test_every_column_of_nvidia_smi_is_read():
    (gpu,) = parse_nvidia_smi("NVIDIA GeForce RTX 4050 Laptop GPU, 6141, 6000, 581.86\n")
    assert (gpu.name, gpu.vram_total_mb) == ("NVIDIA GeForce RTX 4050 Laptop GPU", 6141)
    assert (gpu.vram_free_mb, gpu.driver) == (6000, "581.86")


def test_a_missing_or_failing_nvidia_smi_means_no_graphics_card():
    assert parse_nvidia_smi("NVIDIA-SMI has failed\n") == parse_nvidia_smi(None) == ()


def test_this_computer_can_be_described():
    report = detect_hardware()
    assert report.cpu_name and report.cpu_threads > 0 and report.ram_total_mb > 0
    assert report.to_dict()["os"] == report.os
