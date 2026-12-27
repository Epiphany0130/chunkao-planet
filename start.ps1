$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (!(Get-Command java -ErrorAction SilentlyContinue) -and (Test-Path 'D:\application\JDK\bin\java.exe')) {
  $env:JAVA_HOME='D:\application\JDK'
  $env:Path="$env:JAVA_HOME\bin;$env:Path"
}
$jar='target/planet-0.1.0.jar'
if (!(Test-Path $jar)) {
  $maven=Get-Command mvn.cmd -ErrorAction SilentlyContinue
  $command=if($maven){$maven.Source}else{'D:\application\IntelliJ IDEA 2026.2.3\plugins\maven-plugin\lib\maven3\bin\mvn.cmd'}
  npm.cmd ci --prefix web
  if($LASTEXITCODE){exit $LASTEXITCODE}
  npm.cmd run build --prefix web
  if($LASTEXITCODE){exit $LASTEXITCODE}
  & $command package
  if($LASTEXITCODE){exit $LASTEXITCODE}
}
java -jar $jar --server.port=18080
