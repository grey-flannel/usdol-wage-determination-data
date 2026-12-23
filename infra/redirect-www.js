// CloudFront viewer-request function: send every other name to the primary domain, path and query kept. Terraform fills
// in the domain (site.tf).
function handler(event) {
  var request = event.request;
  if (request.headers.host.value === '${domain}') {
    return request;
  }
  var query = [];
  for (var name in request.querystring) {
    var parameter = request.querystring[name];
    var values = parameter.multiValue ? parameter.multiValue : [parameter];
    for (var i = 0; i < values.length; i++) {
      query.push(name + '=' + values[i].value);
    }
  }
  var location = 'https://${domain}' + request.uri + (query.length ? '?' + query.join('&') : '');
  return {
    statusCode: 301,
    statusDescription: 'Moved Permanently',
    headers: {location: {value: location}},
  };
}
