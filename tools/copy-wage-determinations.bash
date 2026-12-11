#!/usr/bin/env bash

version=$(uv run python -c "from importlib.metadata import version; print(version('usdol-wage-determination-model'))")
target="wage-determinations/${version}"

mkdir -p "${target}"

cp data/wage-determinations/AZ/AZ20220031.0.json "${target}/"
cp data/wage-determinations/AZ/AZ20240039.7.json "${target}/"
# cp data/wage-determinations/CA/CA20240018.20.json "${target}/"
cp data/wage-determinations/CA/CA20260018.5.json "${target}/"
cp data/wage-determinations/CO/CO20230022.8.json "${target}/"
cp data/wage-determinations/GA/GA20220313.0.json "${target}/"
cp data/wage-determinations/ID/ID20230104.0.json "${target}/"
# cp data/wage-determinations/IN/IN20240002.27.json "${target}/"
# cp data/wage-determinations/MI/MI20240101.11.json "${target}/"
cp data/wage-determinations/MN/MN20240160.0.json "${target}/"
cp data/wage-determinations/MO/MO20220050.3.json "${target}/"
cp data/wage-determinations/NH/NH20200021.4.json "${target}/"
cp data/wage-determinations/NM/NM20210047.5.json "${target}/"
cp data/wage-determinations/NM/NM20240044.0.json "${target}/"
cp data/wage-determinations/NM/NM20260044.1.json "${target}/"
# TODO holidays and complexity cp data/wage-determinations/NY/NY20210025.3.json "${target}/"
# TODO holidays and complexity cp data/wage-determinations/NY/NY20240026.6.json "${target}/"
# TODO holidays and complexity cp data/wage-determinations/NY/NY20240110.0.json "${target}/"
# TODO holidays and complexity cp data/wage-determinations/NY/NY20250116.0.json "${target}/"
cp data/wage-determinations/NY/NY20260002.2.json "${target}/"
cp data/wage-determinations/OH/OH20220086.6.json "${target}/"
# TODO HAS COMPLEXITY cp data/wage-determinations/OR/OR20210031.0.json "${target}/"
# TODO HAS COMPLEXITY cp data/wage-determinations/OR/OR20180022.4.json "${target}/"
cp data/wage-determinations/PA/PA20240101.7.json "${target}/"
cp data/wage-determinations/TX/TX20220249.1.json "${target}/"
cp data/wage-determinations/TX/TX20230249.0.json "${target}/"
cp data/wage-determinations/TX/TX20240271.7.json "${target}/"
cp data/wage-determinations/TX/TX20240275.7.json "${target}/"
cp data/wage-determinations/UT/UT20240087.0.json "${target}/"
cp data/wage-determinations/VA/VA20240162.1.json "${target}/"
cp data/wage-determinations/VT/VT20240025.2.json "${target}/"

# The source documents are the fixtures for the golden-file tests
for record in "${target}"/*.json; do
    name=$(basename "${record}" .json)
    cp "data/documents/${name:0:2}/${name}.txt" tests/documents/
done
