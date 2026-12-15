// Isolate one release module. Pass the actual sample sheet and deliberately
// unsorted matrix through the module's normal Nextflow staging and R template.
include { LIMMA_DIFFERENTIAL } from './limma/main'

workflow {
    if (params.study_type != 'generic_matrix' || params.differential_method != 'limma' ||
        params.limma_use_voom || params.features_id_col != 'feature_id' ||
        params.observations_id_col != 'sample' || params.round_digits != -1) {
        error 'Unexpected analysis profile'
    }
    contrasts = channel.fromPath(params.contrasts, checkIfExists: true)
        .splitCsv(header: true)
        .map { row ->
            tuple([id: row.id, params: params, blocking: null], row.variable,
                  row.reference, row.target, null, null)
        }
    inputs = tuple([id: 'synthetic'], file(params.input), file(params.matrix))
    LIMMA_DIFFERENTIAL(contrasts, inputs)
}
