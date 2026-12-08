$ErrorActionPreference="Stop"
$b=(Resolve-Path .tools/parity-build).Path
$java=(Get-ChildItem $b -Directory -Filter 'zulu*'|Select-Object -First 1).FullName
$native=(Resolve-Path '.tools/parity-cic/jnetpcap/win/jnetpcap-1.4.r1425').Path
$env:Path="$env:SystemRoot/System32/Npcap;$native;$env:Path"
$cp="$b;$b/math.jar;$b/slf4j.jar;$native/jnetpcap.jar"
$out=(Resolve-Path diagnostics/feature_parity).Path
& "$java/bin/javac.exe" -encoding UTF-8 -cp $cp -sourcepath "$b/src/main/java" -d $b "$out/HistoricalProbe.java"
if($LASTEXITCODE){exit $LASTEXITCODE}
& "$java/bin/java.exe" "-Djava.library.path=$native" -cp $cp HistoricalProbe "$out/shared.pcap" "$out"
exit $LASTEXITCODE
