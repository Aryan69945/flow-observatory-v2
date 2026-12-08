$ErrorActionPreference="Stop"
$b=(Resolve-Path .tools/parity-build).Path
$j=(Get-ChildItem $b -Directory -Filter 'zulu*'|Select-Object -First 1).FullName
$n=(Resolve-Path .tools/parity-cic/jnetpcap/win/jnetpcap-1.4.r1425).Path
$env:Path="$env:SystemRoot/System32/Npcap;$n;$env:Path"
$o=(Resolve-Path diagnostics/feature_parity).Path
if((Get-FileHash "$b/v2.jar").Hash -ne "103E804C7164C46235CFAD88BC4C965D8E85749C02DEB3EE2D58340F70378121"){throw "Reference archive hash mismatch"}
& "$j/bin/javac" -cp "$n/jnetpcap.jar;$b/v2.jar" -d $b "$o/V2Probe.java"
if($LASTEXITCODE){exit $LASTEXITCODE}
& "$j/bin/java" "-Djava.library.path=$n" -cp "$b;$n/jnetpcap.jar;$b/v2.jar" V2Probe "$o/shared.pcap" "$o"
exit $LASTEXITCODE
